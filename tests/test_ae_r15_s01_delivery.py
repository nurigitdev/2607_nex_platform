"""Actual PostgreSQL delivery recovery; every execution port is fenced off."""
from copy import deepcopy
import json,os
from pathlib import Path
import pytest
from sqlalchemy import text
from nsl.core import STRING,record_type
from nex_nsl_primary_host import NativePrimaryError
from r15_primary_environment import environment
from r15_primary_assembly import Assembly
from test_ae_r14_s04_protected_write import VoucherProvider

pytestmark=pytest.mark.skipif(not os.environ.get('NEX_R15_S01_DATABASE_CONFIG'),reason='Explicit isolated R15 test databases required')


def assembly(env):
    p=VoucherProvider(env)
    a=Assembly(env,payload=p.payload(),tool_id='FINANCE.CREATE_VOUCHER_DRAFT',scope='finance:voucher:write',provider=p,verification=p.verify,operation='CREATE_DRAFT',result_type=record_type('VoucherDraft',voucher_no=STRING).to_data())
    return a,p


def lose_ack(a,monkeypatch,phase):
    original=a.store.result
    def fail(value):
        receipt=original(value)
        if value['phase']==phase:raise ConnectionError('Injected stored Result acknowledgement loss')
        return receipt
    monkeypatch.setattr(a.store,'result',fail)


def forbidden(*_,**__):pytest.fail('Delivery recovery called an execution/provider port')


def test_durable_completed_result_delivery_recovers_without_write_or_resume(monkeypatch):
    with environment()as env:
        a,p=assembly(env);assert a.run('SUSPEND')['disposition']=='WAITING';a.approve();lose_ack(a,monkeypatch,'RESUME')
        with pytest.raises(NativePrimaryError):a.run('RESUME')
        raw=a.store.load('RESUME');snapshot=json.dumps(raw,sort_keys=True)
        assert raw['result_envelope']['runtime_result']['write']['commit_state']=='COMMITTED'and p.calls==1
        with env.engines['ae'].connect()as c:assert c.execute(text('SELECT state FROM ae_executable_step')).scalar_one()=='BLOCKED'
        a.worker.resolve=forbidden;monkeypatch.setattr(a.service,'execute',forbidden);monkeypatch.setattr(a.service,'prepare_resume',forbidden);monkeypatch.setattr(p,'execute',forbidden)
        job=a.delivery.enqueue(a.jobs,phase='RESUME');claim=a.worker.claim_next();result=a.worker(claim)
        assert result['disposition']=='SUCCEEDED'and result['provider_calls']==0
        assert result['runtime_job_state']=='DONE'and result['automatic_write_retries']==0
        assert json.dumps(a.store.load('RESUME'),sort_keys=True)==snapshot
        assert a.delivery.enqueue(a.jobs,phase='RESUME')['runtime_job_id']==job['runtime_job_id']
        assert a.worker.run_once()is None
        with pytest.raises(NativePrimaryError):a.worker(claim)
        with env.engines['ae'].connect()as c:
            assert c.execute(text('SELECT count(*) FROM ae_step_result')).scalar_one()==1
            assert c.execute(text('SELECT completed_at FROM ae_executable_step')).scalar_one()is not None
            assert c.execute(text('SELECT phase FROM ae_agent_execution')).scalar_one()=='RESULT_VERIFY'
            assert c.execute(text('SELECT count(*) FROM ae_native_primary_progress WHERE sequence=4')).scalar_one()==1
            assert c.execute(text('SELECT count(*) FROM ae_native_primary_delivery')).scalar_one()==1
            assert c.execute(text('SELECT count(*) FROM ae_native_nsl_checkpoint WHERE consumed=TRUE')).scalar_one()==1
        assert p.calls==1


def test_waiting_delivery_recovery_does_not_publish_approval_twice(monkeypatch):
    with environment()as env:
        a,p=assembly(env);lose_ack(a,monkeypatch,'SUSPEND')
        with pytest.raises(NativePrimaryError):a.run('SUSPEND')
        original=len(a.ports.calls);a.delivery.enqueue(a.jobs,phase='SUSPEND');result=a.worker.run_once()
        assert result['disposition']=='WAITING'and result['native_wait_ref']==a.store.wait_ref()
        assert len(a.ports.calls)==original and p.calls==0
        with env.engines['ae'].connect()as c:assert c.execute(text('SELECT count(*) FROM ae_native_primary_progress')).scalar_one()==3

@pytest.mark.parametrize('fault',['scope','tenant','subject','lease','expired','admission','result_hash','ciphertext','progress','step','plan','receipt','fault_hash','source_active'])
def test_delivery_guards_preserve_result_and_refuse_before_publication(fault,monkeypatch):
    with environment()as env:
        a,p=assembly(env);assert a.run('SUSPEND')['disposition']=='WAITING';a.approve();lose_ack(a,monkeypatch,'RESUME')
        with pytest.raises(NativePrimaryError):a.run('RESUME')
        a.delivery.enqueue(a.jobs,phase='RESUME');assignment=a.worker.claim_next();before=a.store.load('RESUME')
        def mutate(sql,**values):
            with env.engines['ae'].begin()as c:c.execute(text(sql),values)
        if fault=='scope':
            current=a.delivery.current();current['scopes']=[];a.delivery.current=lambda:current
        elif fault in ('tenant','subject'):
            current=a.delivery.current();current[fault+'_id']='other';a.delivery.current=lambda:current
        elif fault=='lease':mutate("UPDATE ae_runtime_job SET lease_until='2000-01-01T00:00:00Z'WHERE runtime_job_id=:id",id=assignment.claim.job['runtime_job_id'])
        elif fault=='expired':mutate("UPDATE ae_native_primary_snapshot SET created_at='2000-01-01T00:00:00Z'")
        elif fault=='admission':a.delivery.admission='9'*64
        elif fault=='result_hash':mutate("UPDATE ae_native_primary_run SET result_hash=:h WHERE phase='RESUME'",h='0'*64)
        elif fault=='ciphertext':
            with env.engines['ae'].connect()as c:raw=bytes(c.execute(text("SELECT body FROM ae_native_primary_run WHERE phase='RESUME'")).scalar_one())
            mutate("UPDATE ae_native_primary_run SET body=:body WHERE phase='RESUME'",body=raw[:-1]+bytes([raw[-1]^1]))
        elif fault=='progress':mutate('UPDATE ae_native_primary_progress SET event_hash=:h WHERE sequence=1',h='0'*64)
        elif fault=='step':mutate('UPDATE ae_executable_step SET step_contract_hash=:h',h='sha256:'+'0'*64)
        elif fault=='plan':mutate("UPDATE ae_executable_plan SET plan_hash=:h,plan_json=jsonb_set(plan_json,'{executable_plan_hash}',CAST(:body AS JSONB))",h='sha256:'+'0'*64,body=json.dumps('sha256:'+'0'*64))
        elif fault=='receipt':mutate('UPDATE ae_native_nsl_outcome SET record_hash=:h',h='sha256:'+'0'*64)
        elif fault=='fault_hash':mutate("UPDATE ae_native_primary_delivery_fault SET result_hash=:h WHERE phase='RESUME'",h='0'*64)
        elif fault=='source_active':
            with env.engines['ae'].connect()as c:original=c.execute(text("SELECT runtime_job_id FROM ae_native_primary_attempt WHERE phase='RESUME'")).scalar_one()
            mutate("UPDATE ae_runtime_job SET state='RUNNING',lease_owner='source-worker',lease_token='source-token',lease_until='2099-01-01T00:00:00Z'WHERE runtime_job_id=:id",id=original)
        a.worker.resolve=forbidden
        with pytest.raises(NativePrimaryError):a.worker(assignment)
        with env.engines['ae'].connect()as c:
            assert c.execute(text('SELECT count(*) FROM ae_native_primary_delivery')).scalar_one()==0
            assert c.execute(text('SELECT count(*) FROM ae_step_result')).scalar_one()==0
            assert c.execute(text('SELECT count(*) FROM ae_native_primary_progress WHERE sequence=4')).scalar_one()==0
        assert p.calls==1


def test_partial_delivery_failure_rolls_back_and_same_lease_can_retry_only_delivery(monkeypatch):
    with environment()as env:
        a,p=assembly(env);a.run('SUSPEND');a.approve();lose_ack(a,monkeypatch,'RESUME')
        with pytest.raises(NativePrimaryError):a.run('RESUME')
        a.delivery.enqueue(a.jobs,phase='RESUME');assignment=a.worker.claim_next()
        import nex_ae_api.nsl_native_primary_delivery as module
        original=module.persist_step_result_in_session
        def unavailable(*_,**__):raise ConnectionError('Injected failure after terminal progress insertion')
        monkeypatch.setattr(module,'persist_step_result_in_session',unavailable)
        with pytest.raises(NativePrimaryError):a.worker(assignment)
        with env.engines['ae'].connect()as c:
            assert c.execute(text('SELECT count(*) FROM ae_native_primary_progress WHERE sequence=4')).scalar_one()==0
            assert c.execute(text('SELECT count(*) FROM ae_native_primary_delivery')).scalar_one()==0
            assert c.execute(text('SELECT count(*) FROM ae_step_result')).scalar_one()==0
            assert c.execute(text('SELECT state FROM ae_runtime_job WHERE runtime_job_id=:id'),dict(id=assignment.claim.job['runtime_job_id'])).scalar_one()=='RUNNING'
        monkeypatch.setattr(module,'persist_step_result_in_session',original)
        assert a.worker(assignment)['disposition']=='SUCCEEDED'and p.calls==1


def test_uncertain_commit_delivery_preserves_reconciliation_without_provider_retry(monkeypatch):
    with environment()as env:
        a,p=assembly(env);a.run('SUSPEND');a.approve();p.unknown=True;lose_ack(a,monkeypatch,'RESUME')
        with pytest.raises(NativePrimaryError):a.run('RESUME')
        assert a.store.load('RESUME')['result_envelope']['runtime_result']['write']['commit_state']=='UNKNOWN_COMMIT_STATE'
        a.delivery.enqueue(a.jobs,phase='RESUME');a.worker.resolve=forbidden
        result=a.worker.run_once();assert result['disposition']=='RECONCILIATION_REQUIRED'and p.calls==1
        assert a.store.load('RESUME')['result_envelope']['runtime_result']['write']['commit_state']=='UNKNOWN_COMMIT_STATE'
        with env.engines['ae'].connect()as c:assert c.execute(text('SELECT count(*) FROM ae_step_result')).scalar_one()==0
