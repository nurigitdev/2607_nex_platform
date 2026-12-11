"""Real native compiler -> planner -> Queue -> Worker -> protected EOS."""
import os
from pathlib import Path
from uuid import uuid4
import pytest
from sqlalchemy import text
from nsl.core import STRING,record_type
from r15_primary_environment import environment
from r15_primary_assembly import Assembly
from test_ae_r14_s04_protected_write import VoucherProvider
from nex_nsl_primary_host import NativePrimaryError
from nex_ae_api.runtime_jobs import RuntimeJobError

pytestmark=pytest.mark.skipif(not os.environ.get('NEX_R15_S01_DATABASE_CONFIG'),reason='Explicit isolated R15 test databases required')


def test_native_primary_planner_queue_worker_actual_voucher(monkeypatch):
    with environment()as env:
        p=VoucherProvider(env)
        a=Assembly(env,payload=p.payload(),tool_id='FINANCE.CREATE_VOUCHER_DRAFT',scope='finance:voucher:write',provider=p,verification=p.verify,operation='CREATE_DRAFT',result_type=record_type('VoucherDraft',voucher_no=STRING).to_data())
        observed=[];errors=[];shadow_errors=[]
        observer=a.service.observer
        def shadow_probe(*args):
            try:return observer(*args)
            except Exception as e:
                import traceback
                shadow_errors.append((type(e).__name__,getattr(e,'path',None),[(Path(t.filename).name,t.lineno,t.name)for t in traceback.extract_tb(e.__traceback__)[-4:]]));raise
        a.service.observer=shadow_probe
        import nex_ae_api.nsl_native_primary_worker as module
        from r15_primary_capture import capture
        capture(module,a,monkeypatch)
        original=module.execute_primary
        async def probe(**kw):
            out=await original(**kw);observed.append((out['transport'],None if out['result']is None else out['result']['path']));return out
        monkeypatch.setattr(module,'execute_primary',probe)
        for name in ('put','get'):
            method=getattr(a.snapshots,name)
            def wrapped(v,method=method,name=name):
                try:return method(v)
                except Exception as e:errors.append((name,type(e).__name__,getattr(e,'path',None)));raise
            monkeypatch.setattr(a.snapshots,name,wrapped)
        try:
            waiting=a.run('SUSPEND');assert waiting['disposition']=='WAITING'and p.calls==0
            comparison=a.store.load('SUSPEND')['evidence']['read_comparison'];assert comparison['status']=='MATCH',comparison
            assert comparison['live_read_calls']==comparison['live_write_calls']==0
            a.approve();done=a.run('RESUME')
        except NativePrimaryError as e:pytest.fail(str((e.path,getattr(a,'last_port_error',None),a.ports.calls[-5:],observed,errors)))
        assert done['disposition']=='SUCCEEDED' and p.calls==1
        assert waiting['comparison_status']==done['comparison_status']=='MATCH',(waiting,done,shadow_errors)
        result=a.store.load('RESUME');native=result['result_envelope']['runtime_result']
        assert result['evidence']['write_comparison']['status']=='MATCH',result['evidence']['write_comparison']
        assert result['evidence']['write_comparison']['live_write_calls']==0
        assert native['status']=='COMPLETED'and native['write']['commit_state']=='COMMITTED'and native['verification']['status']=='VERIFIED'
        with env.engines['ae'].connect()as c:
            assert c.execute(text('SELECT count(*) FROM ae_native_primary_run')).scalar_one()==2
            assert c.execute(text('SELECT count(*) FROM ae_step_result')).scalar_one()==1
            assert c.execute(text("SELECT state FROM ae_executable_step")).scalar_one()=='SUCCEEDED'
        with env.engines['eos'].connect()as c:assert c.execute(text('SELECT count(*) FROM eos_voucher_draft')).scalar_one()==1

@pytest.mark.parametrize('fault',['lost_commit_response','verification_failed','requested_storage_failed','outcome_storage_failed','policy_revision_changed'])
def test_native_worker_protected_failure_boundaries(fault):
    with environment()as env:
        p=VoucherProvider(env)
        a=Assembly(env,payload=p.payload(),tool_id='FINANCE.CREATE_VOUCHER_DRAFT',scope='finance:voucher:write',provider=p,verification=p.verify,operation='CREATE_DRAFT',result_type=record_type('VoucherDraft',voucher_no=STRING).to_data())
        assert a.run('SUSPEND')['disposition']=='WAITING';a.approve()
        if fault=='lost_commit_response':p.unknown=True
        if fault=='verification_failed':
            original=p.verify;a.ports.verification=lambda q:original(q)|dict(matched=False,reason_code='INJECTED_MISMATCH')
        def unavailable(*_):raise ConnectionError('Injected durable port failure')
        if fault=='requested_storage_failed':a.ports.requested.record_requested=unavailable
        if fault=='outcome_storage_failed':a.state.record_outcome=unavailable
        if fault=='policy_revision_changed':
            original=a.ports.policy.authorize_write;calls=[]
            def changed(q):
                result=original(q);calls.append(1)
                if len(calls)==1:
                    from r15_primary_environment import SCOPES
                    member=env.oa.registry.get_membership(tenant_id=env.tenant,subject_id=env.subject)
                    env.oa.registry.replace_authority(tenant_id=env.tenant,subject_id=env.subject,payload=dict(expected_revision=member['membership']['revision'],roles=['employee'],scopes=[s for s in SCOPES if s!='finance:voucher:write']))
                return result
            a.ports.policy.authorize_write=changed
        try:result=a.run('RESUME')
        except NativePrimaryError as e:
            assert fault in ('requested_storage_failed','outcome_storage_failed','policy_revision_changed'),(fault,e.path,getattr(a,'last_port_error',None))
            result=None
        assert p.calls==int(fault in ('lost_commit_response','verification_failed','outcome_storage_failed'))
        with env.engines['eos'].connect()as c:assert c.execute(text('SELECT count(*) FROM eos_voucher_draft')).scalar_one()==p.calls
        if fault=='lost_commit_response':
            native=a.store.load('RESUME')['result_envelope']['runtime_result']
            assert result['disposition']=='RECONCILIATION_REQUIRED'
            assert native['write']['commit_state']=='UNKNOWN_COMMIT_STATE'
        if result is not None:assert result['automatic_write_retries']==0
        with env.engines['ae'].connect()as c:
            step=c.execute(text('SELECT state FROM ae_executable_step')).scalar_one()
            assert step!='READY'
            assert c.execute(text("SELECT count(*) FROM ae_native_primary_attempt WHERE phase='RESUME'")).scalar_one()==1
        # Any second automatic resume is fenced before reaching a provider.
        before=p.calls
        try:a.run('RESUME')
        except (NativePrimaryError,RuntimeJobError):pass
        assert p.calls==before


def native_apply(env,provider,payload,tool,scope,operation='CREATE'):
    a=Assembly(env,payload=payload,tool_id=tool,scope=scope,provider=provider,verification=provider.verify,operation=operation)
    assert a.run('SUSPEND')['disposition']=='WAITING'
    a.approve();result=a.run('RESUME');execution=a.store.load('RESUME')
    assert result['automatic_write_retries']==0
    evidence=execution['evidence']
    assert evidence['failure_path']is None,(evidence,getattr(a,'last_port_error',None))
    return a,evidence|dict(result=execution['result_envelope']['runtime_result'])

def test_native_primary_actual_project_application_committee_membership_and_deactivate():
    from r14_project_provider import ProjectProvider
    with environment()as env:
        p=ProjectProvider(env);base=dict(tenant_id=env.tenant,requester_subject_id=env.subject)
        payload=base|dict(application_id=p.app_id,purpose_type='D',name='Native approved Project',project_owner_subject_id=env.subject,project_manager_subject_id='member-a',nvt_project_id=p.nvt,currency='KRW',initial_members=[])
        _,view=native_apply(env,p,payload,'PROJECT.APPLICATION.CREATE','project:application:create','CREATE_DRAFT')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        _,view=native_apply(env,p,base|dict(project_request_code=p.request_code,expected_version=p.application['version']),'PROJECT.APPLICATION.SUBMIT','project:application:submit','UPDATE')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        submitted=p.last
        _,view=native_apply(env,p,base|dict(project_request_code=p.request_code,expected_version=submitted['version'],approval_policy_id=p.policy_id),'PROJECT.APPLICATION.REQUEST_APPROVAL','project:application:request-approval')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        with env.engines['eos'].connect()as c:assert c.execute(text('SELECT count(*) FROM eos_project WHERE tenant_id=:tenant'),dict(tenant=env.tenant)).scalar_one()==0
        first=p.committee_decision('TEAM_LEAD');assert first['application_state']!='APPROVED'
        final=p.committee_decision('CEO');assert final['application_state']=='APPROVED',final
        with env.engines['eos'].connect()as c:
            row=c.execute(text('SELECT project_id,origin,status,project_code FROM eos_project WHERE tenant_id=:tenant'),dict(tenant=env.tenant)).mappings().one()
            assert row['origin']=='APPROVED_APPLICATION'and row['status']=='ACTIVE'
            p.project=str(row['project_id']);assert row['project_code']==final['approved_project_code']
        assert p.sync_authorization()>=1
        # All subsequent business mutations also run through native approval/claim.
        membership=base|dict(operation='PROJECT.MEMBERSHIP.ADD',project_id=p.project,target_subject_id='member-b',project_membership_id=str(uuid4()),member_role='MEMBER')
        _,view=native_apply(env,p,membership,'PROJECT.MEMBERSHIP.ADD','project:membership:manage')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        p.sync_authorization()
        batch=base|dict(project_id=p.project,target_subject_ids=['member-a','member-b'],member_role='MEMBER',resolution_evidence_hash='sha256:'+'a'*64)
        _,view=native_apply(env,p,batch,'PROJECT.MEMBERSHIP.ADD_MANY','project:membership:manage')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        p.sync_authorization()
        _,view=native_apply(env,p,base|dict(operation='PROJECT.MEMBERSHIP.REMOVE',project_id=p.project,target_subject_id='member-b'),'PROJECT.MEMBERSHIP.REMOVE','project:membership:manage','UPDATE')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        p.sync_authorization()
        with env.engines['eos'].connect()as c:
            member=c.execute(text('SELECT status FROM eos_project_member WHERE tenant_id=:tenant AND subject_id=:subject'),dict(tenant=env.tenant,subject='member-b')).scalar_one();assert member=='REMOVED'
        _,view=native_apply(env,p,base|dict(operation='PROJECT.PROJECT.DEACTIVATE',project_id=p.project,expected_version=1),'PROJECT.PROJECT.DEACTIVATE','project:project:admin','UPDATE')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        with env.engines['eos'].connect()as c:assert c.execute(text('SELECT status FROM eos_project WHERE tenant_id=:tenant AND project_id=:project'),dict(tenant=env.tenant,project=p.project)).scalar_one()=='INACTIVE'
        assert len(p.calls)==7
        # The installed retirement remains a negative; no legacy switch is enabled.
        _,view=native_apply(env,p,base|dict(operation='PROJECT.PROJECT.CREATE',project_id=str(uuid4())),'PROJECT.PROJECT.CREATE','project:project:create')
        assert view['outcome']['commit_state']=='NOT_COMMITTED'and view['outcome']['reason_code']=='EOS_PROJECT_DIRECT_CREATE_RETIRED',view

@pytest.mark.parametrize('language',['0.1','0.2'])
def test_native_primary_read_plan_worker_with_recorded_read_replay(language,monkeypatch):
    with environment()as env:
        p=VoucherProvider(env)
        a=Assembly(env,payload=p.payload(),tool_id='FINANCE.CREATE_VOUCHER_DRAFT',scope='finance:voucher:write',provider=p,verification=p.verify,operation='CREATE_DRAFT',result_type=record_type('VoucherDraft',voucher_no=STRING).to_data(),read_only=True,language=language)
        import nex_ae_api.nsl_native_primary_worker as module
        from r15_primary_capture import capture
        capture(module,a,monkeypatch)
        done=a.run('READ')
        assert done['disposition']=='SUCCEEDED'and done['comparison_status']=='MATCH',done
        native=a.store.load('READ')
        assert native['evidence']['read_comparison']['status']=='MATCH'
        assert native['result_envelope']['runtime_result']['schema_version']==('1.0'if language=='0.1'else'1.1')
        assert p.calls==0

@pytest.mark.parametrize('when',['before_execution','after_recording'])
def test_explicit_replay_scope_missing_or_revoked_never_changes_primary(when,monkeypatch):
    with environment()as env:
        p=VoucherProvider(env)
        a=Assembly(env,payload=p.payload(),tool_id='FINANCE.CREATE_VOUCHER_DRAFT',scope='finance:voucher:write',provider=p,verification=p.verify,operation='CREATE_DRAFT',result_type=record_type('VoucherDraft',voucher_no=STRING).to_data())
        import nex_ae_api.nsl_native_primary_worker as module
        native_calls=[];original_execute=module.execute_primary
        async def native_probe(**kw):
            out=await original_execute(**kw)
            native_calls.append((kw['document']['action'],out['transport'],None if out['result']is None else out['result']['path']))
            return out
        monkeypatch.setattr(module,'execute_primary',native_probe)
        from r15_primary_environment import SCOPES
        def revoke():
            m=env.oa.registry.get_membership(tenant_id=env.tenant,subject_id=env.subject)
            env.oa.registry.replace_authority(tenant_id=env.tenant,subject_id=env.subject,payload=dict(expected_revision=m['membership']['revision'],roles=['employee'],scopes=SCOPES))
        if when=='before_execution':revoke()
        else:
            original=a.snapshots.get;calls=[]
            def get(v):
                if not calls:revoke()
                calls.append(1);return original(v)
            monkeypatch.setattr(a.snapshots,'get',get)
        waiting=a.run('SUSPEND')
        assert waiting['disposition']=='WAITING'and waiting['comparison_status']=='ERROR'and p.calls==0
        assert a.store.load('SUSPEND')['result_envelope']['runtime_result']['status']=='WAITING_FOR_APPROVAL'
        a.approve()
        if when=='after_recording':
            # The frozen Python and Rust checkpoint contracts bind the complete
            # security projection. An OA revision/scope change after suspension
            # must not be hidden as a harmless comparison failure.
            with pytest.raises(NativePrimaryError):a.run('RESUME')
            assert p.calls==0 and a.store.load('RESUME')is None
            with env.engines['ae'].connect()as c:
                row=c.execute(text('SELECT claim_id,consumed FROM ae_native_nsl_checkpoint')).one()
                assert row[0]is None and row[1]is False
                assert c.execute(text('SELECT state FROM ae_executable_step')).scalar_one()=='BLOCKED'
            return
        done=a.run('RESUME')
        assert done['disposition']=='SUCCEEDED'and done['comparison_status']=='ERROR'and p.calls==1
        result=a.store.load('RESUME')['result_envelope']['runtime_result']
        assert result['write']['commit_state']=='COMMITTED'and result['verification']['status']=='VERIFIED'
        assert 'nsl:replay:read'not in env.oa.effective_authorization(tenant_id=env.tenant,subject_id=env.subject)['scopes']
        assert done['automatic_write_retries']==0


def test_comparison_failure_with_unchanged_authority_does_not_change_primary(monkeypatch):
    with environment()as env:
        p=VoucherProvider(env)
        a=Assembly(env,payload=p.payload(),tool_id='FINANCE.CREATE_VOUCHER_DRAFT',scope='finance:voucher:write',provider=p,verification=p.verify,operation='CREATE_DRAFT',result_type=record_type('VoucherDraft',voucher_no=STRING).to_data())
        def unavailable(_):raise NativePrimaryError('$.snapshot.unavailable')
        monkeypatch.setattr(a.snapshots,'get',unavailable)
        assert a.run('SUSPEND')['disposition']=='WAITING'
        a.approve();done=a.run('RESUME')
        assert done['disposition']=='SUCCEEDED'and done['comparison_status']=='ERROR'
        assert p.calls==1 and done['automatic_write_retries']==0
        native=a.store.load('RESUME')['result_envelope']['runtime_result']
        assert native['write']['commit_state']=='COMMITTED'and native['verification']['status']=='VERIFIED'


def test_replay_snapshot_current_scope_and_cross_tenant_refuse_before_unseal(monkeypatch):
    with environment()as env:
        p=VoucherProvider(env)
        a=Assembly(env,payload=p.payload(),tool_id='FINANCE.CREATE_VOUCHER_DRAFT',scope='finance:voucher:write',provider=p,verification=p.verify,operation='CREATE_DRAFT',result_type=record_type('VoucherDraft',voucher_no=STRING).to_data())
        assert a.run('SUSPEND')['comparison_status']=='MATCH'
        record=a.store.load('SUSPEND')['evidence']['read_comparison']['calls'][0]['result_ref']
        assert a.snapshots.get(dict(tenant_id=env.tenant,reference=record))
        monkeypatch.setattr(a.store,'_open',lambda *_:pytest.fail('Snapshot unsealed before authorization'))
        for v in (dict(tenant_id='other',reference=record),dict(tenant_id=env.tenant,reference=record|dict(tenant_id='other'))):
            with pytest.raises(NativePrimaryError):a.snapshots.get(v)
        from r15_primary_environment import SCOPES
        m=env.oa.registry.get_membership(tenant_id=env.tenant,subject_id=env.subject)
        env.oa.registry.replace_authority(tenant_id=env.tenant,subject_id=env.subject,payload=dict(expected_revision=m['membership']['revision'],roles=['employee'],scopes=SCOPES))
        with pytest.raises(NativePrimaryError)as e:a.snapshots.get(dict(tenant_id=env.tenant,reference=record))
        assert e.value.path=='$.snapshot.principal'

@pytest.mark.parametrize('method',['put','get'])
def test_observational_snapshot_io_failure_does_not_change_native_write(method,monkeypatch):
    with environment()as env:
        p=VoucherProvider(env)
        a=Assembly(env,payload=p.payload(),tool_id='FINANCE.CREATE_VOUCHER_DRAFT',scope='finance:voucher:write',provider=p,verification=p.verify,operation='CREATE_DRAFT',result_type=record_type('VoucherDraft',voucher_no=STRING).to_data())
        def unavailable(*_,**__):raise ConnectionError('Injected observational Snapshot IO failure')
        monkeypatch.setattr(a.snapshots,method,unavailable)
        waiting=a.run('SUSPEND');assert waiting['disposition']=='WAITING'and waiting['comparison_status']=='ERROR'
        a.approve();done=a.run('RESUME')
        assert done['disposition']=='SUCCEEDED'and done['comparison_status']=='ERROR'and p.calls==1
        native=a.store.load('RESUME')['result_envelope']['runtime_result']
        assert native['write']['commit_state']=='COMMITTED'and native['verification']['status']=='VERIFIED'
