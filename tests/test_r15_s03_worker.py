"""Actual Queue/Worker keeps its persisted Primary on Watch failure."""
from copy import deepcopy
from datetime import UTC,datetime
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4
import json
from sqlalchemy import text
from r15_s03_support import ROOT,watch,admission,LIMITS
from nex_nsl_watch import ReplayWatchObserver
from nex_nsl_watch.model import PARENT,digest,canonical
from nex_ae_api.nsl_native_primary_store import NativePrimaryStore
from nex_ae_api.nsl_native_primary_worker import NativePrimaryService,NativePrimaryWorker
from nex_nsl_primary_validation import validate_execution,validate_progress,validate_snapshot,worker_state
from test_ae_r15_s01_worker import setup


def test_watch_error_is_advisory_after_real_worker_persists_waiting_result():
    cases,sessions,b,unused,jobs,engine=setup();frame=deepcopy(cases[0]['frame']);b['admission_sha256']=PARENT
    with sessions.begin()as s:s.execute(text('DELETE FROM ae_native_primary_binding'))
    store=NativePrimaryStore(sessions,binding=b,key=b'k'*32,authorize=lambda:None,validate_progress=validate_progress,validate_execution=validate_execution,validate_snapshot=validate_snapshot,worker_state=worker_state);store.bind()
    rows=deepcopy(cases[0]['rpc']);calls=[]
    def dispatch(method,args,cancel):
        calls.append(method);row=rows.pop(0);assert row['method']==method and row['arguments']==args
        return row['result']
    a=admission();w=watch({'prefix':'read_replay'})
    principal=deepcopy(frame['job']['principal']);principal['scopes']=list(set(principal['scopes'])|{'nsl:replay:read'})
    snapshots=SimpleNamespace(store=store,current=lambda:principal)
    fixture=json.loads((ROOT/'tests/data/r15-s01-primary/read-0.1.json').read_bytes())
    # Deliberately invalid original-Job pin fails before any Replay value read.
    observer=ReplayWatchObserver(watch=w,admission=a,case_id='prefix',snapshots=snapshots,nso_bytes=bytes.fromhex(fixture['nso_hex']),catalog_document=fixture['catalog'],job_sha256='sha256:'+'0'*64)
    service=NativePrimaryService(environment='test',executable=a.executable,expected_binary_sha256=a.expected_binary_sha256,admission_sha256=PARENT,store=store,frame_factory=lambda _:frame,dispatch=dispatch,observer=observer)
    worker=NativePrimaryWorker(environment='test',tenant_id=b['tenant_id'],jobs=jobs,engine=engine,resolve_service=lambda *_:service)
    stamp=datetime.now(UTC).isoformat();key=str(uuid4())
    jobs.enqueue_unique(tenant_id=b['tenant_id'],runtime_job_id=key,job_type='START_EXECUTION',execution_id=b['agent_execution_id'],executable_step_id=b['executable_step_id'],dedup_key=key,run_after=stamp,payload=dict(native_action='SUSPEND',native_binding_hash=sha256(canonical(b,LIMITS)).hexdigest()),correlation_id='watch-isolated',causation_id=None,now=stamp)
    result=worker.run_once();saved=store.load('SUSPEND')
    assert result['comparison_status']=='ERROR'and result['disposition']=='WAITING'and result['runtime_job_state']=='DONE'
    assert result['native_result_hash']==digest(canonical(saved,LIMITS))
    assert saved['result_envelope']['runtime_result']['status']=='WAITING_FOR_APPROVAL'
    assert result['automatic_write_retries']==0 and 'write.execute'not in calls and not rows
    assert w.report()['status']=='ERROR'and w.report()['counts']['ERROR']==1
    assert worker.run_once()is None
    with sessions()as s:
        assert s.execute(text('SELECT count(*) FROM ae_native_primary_run')).scalar_one()==1
        body=s.execute(text('SELECT body FROM ae_native_primary_run')).scalar_one();assert b'NEX-NSL-RUNTIME-RESULT'not in bytes(body)
    sessions.kw['bind'].dispose()
