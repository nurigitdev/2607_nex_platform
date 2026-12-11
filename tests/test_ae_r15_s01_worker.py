"""Actual AE Queue/plan/step/native Worker; recorded ports are unit-only."""
from copy import deepcopy
from datetime import UTC,datetime,timedelta
from hashlib import sha256
import os,json
from pathlib import Path
from uuid import uuid4
import pytest
from sqlalchemy import text,create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from nex_ae_api.runtime_jobs import SqlAlchemyRuntimeJobQueue
from nex_ae_api.multi_step_engine import SqlAlchemyMultiStepEngine
from nex_ae_api.nsl_native_primary_store import NativePrimaryStore,PROFILE
from nex_ae_api.nsl_native_primary_worker import NativePrimaryService,NativePrimaryWorker
from nex_nsl_primary_host import digest,NativePrimaryError
from nex_nsl_primary_validation import validate_execution,validate_progress,validate_snapshot,worker_state
from nex_nsl_read_transport import canonical
from test_nex_ae_multi_step_engine import _factory,EXECUTION_ID,PLAN_ID,STEP_1_ID,STEP_2_ID,TENANT

ROOT=Path(__file__).resolve().parents[1]
BINARY=Path(os.environ.get('NEX_R15_PRIMARY_HOST',ROOT/('native/nsl-dev-test-primary-host/target/debug/nex-nsl-dev-test-primary-host'+('.exe'if os.name=='nt'else''))))

def setup():
    cases=json.loads((ROOT/'native/nsl-protected-write-host/tests/fixture.json').read_bytes())['cases'];frame=cases[0]['frame'];tenant=frame['job']['principal']['tenant_id'];old_factory=_factory()
    shared=create_engine('sqlite+pysqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
    source=old_factory.kw['bind'].raw_connection();target=shared.raw_connection()
    try:source.driver_connection.backup(target.driver_connection)
    finally:source.close();target.close()
    factory=sessionmaker(shared,expire_on_commit=False)
    with factory.begin()as s:
        # This legacy unit factory predates capability-aware Product resume;
        # add its current query column only inside this new disposable fixture.
        s.execute(text("ALTER TABLE ae_wait_registration ADD COLUMN resume_target_kind TEXT DEFAULT 'EXECUTABLE_STEP'"))
        for table in ('ae_agent_execution','ae_executable_plan','ae_executable_step'):s.execute(text('UPDATE '+table+' SET tenant_id=:t'),{'t':tenant})
        s.execute(text('DELETE FROM ae_executable_step WHERE executable_step_id=:step'),{'step':STEP_2_ID})
        s.execute(text("UPDATE ae_executable_step SET executor_kind='LOCAL_SKILL',skill_binding_json=:binding,output_contract_ref='contract://nex/ae/native-primary-result/v1' WHERE executable_step_id=:step"),dict(step=STEP_1_ID,binding=json.dumps(dict(backend_profile=PROFILE))))
        for ddl in (ROOT/'database/nex-ae-api/native-primary-test-migrations/0001_native_primary.sql').read_text().split(';'):
            ddl=ddl.strip()
            if ddl.startswith('CREATE TABLE ae_native_primary_'):s.execute(text(ddl.replace('DEFAULT now()','DEFAULT CURRENT_TIMESTAMP').replace("CHECK(record_hash ~ '^[0-9a-f]{64}$')",'CHECK(length(record_hash)=64)').replace('octet_length(body)','length(body)')))
        step=s.execute(text('SELECT step_contract_hash FROM ae_executable_step WHERE executable_step_id=:step'),{'step':STEP_1_ID}).scalar_one()
    job=frame['job'];binding=dict(tenant_id=tenant,execution_id=job['execution_id'],agent_execution_id=EXECUTION_ID,executable_plan_id=PLAN_ID,executable_step_id=STEP_1_ID,business_operation_id=frame['business_operation_id'],skill_id=job['skill_id'],skill_version=job['skill_version'],semantic_hash=job['expected_semantic_hash'],package_hash=frame['artifact']['package_hash'],admission_sha256='0'*64,subject_id=job['principal']['subject_id'],input_hash=sha256(canonical(job['inputs'])).hexdigest(),step_contract_hash=step,backend_profile=PROFILE)
    store=NativePrimaryStore(factory,binding=binding,key=b'k'*32,authorize=lambda:None,validate_progress=validate_progress,validate_execution=validate_execution,validate_snapshot=validate_snapshot,worker_state=worker_state);store.bind()
    queue=SqlAlchemyRuntimeJobQueue(factory);engine=SqlAlchemyMultiStepEngine(factory,queue)
    return cases,factory,binding,store,queue,engine

def test_actual_native_worker_waits_resumes_and_persists_real_result_without_python_label(monkeypatch):
    cases,factory,binding,store,queue,engine=setup();rows=[];active={};calls=[]
    import nex_ae_api.nsl_native_primary_worker as module
    original=module.execute_primary;observed=[]
    async def probe(**kwargs):
        out=await original(**kwargs);observed.append(out);return out
    monkeypatch.setattr(module,'execute_primary',probe)
    def dispatch(method,args,cancel):
        calls.append(method);row=rows.pop(0);assert row['method']==method and row['arguments']==args
        return row['result']
    def prepare_resume():
        row=next(r for r in rows if r['method']=='resume');rows.remove(row);return row['result']
    service=NativePrimaryService(environment='test',executable=BINARY,expected_binary_sha256=digest(BINARY.read_bytes()),admission_sha256=binding['admission_sha256'],store=store,frame_factory=lambda _:active['frame'],dispatch=dispatch,prepare_resume=prepare_resume)
    worker=NativePrimaryWorker(environment='test',tenant_id=binding['tenant_id'],jobs=queue,engine=engine,resolve_service=lambda *_:service)
    for index,phase in enumerate(('SUSPEND','RESUME')):
        active['frame']=cases[index]['frame'];rows[:]=deepcopy(cases[index]['rpc']);stamp=datetime.now(UTC).isoformat();job_id=str(uuid4())
        queue.enqueue_unique(tenant_id=binding['tenant_id'],runtime_job_id=job_id,job_type='START_EXECUTION'if index==0 else'RESUME_EXECUTION',execution_id=EXECUTION_ID,executable_step_id=STEP_1_ID,wait_id=None if index==0 else store.wait_ref(),dedup_key='native:'+phase,run_after=stamp,payload=dict(native_action=phase,native_binding_hash=sha256(canonical(binding)).hexdigest()),correlation_id='unit-native',causation_id=None,now=stamp)
        try:result=worker.run_once()
        except NativePrimaryError as e:
            pytest.fail(str((phase,e.path,[(v['transport'],v.get('result',{}).get('path'))for v in observed],calls[-4:])))
        assert result['backend_profile']==PROFILE and result['runtime_job_state']=='DONE',result
        assert result['disposition']==('WAITING'if index==0 else'SUCCEEDED')and not rows
        with factory()as s:
            state=s.execute(text('SELECT state FROM ae_executable_step WHERE executable_step_id=:step'),{'step':STEP_1_ID}).scalar_one();assert state==result['disposition']
            if index==1:
                assert s.execute(text('SELECT phase FROM ae_agent_execution')).scalar_one()=='RESULT_VERIFY'
                assert s.execute(text('SELECT completed_at FROM ae_executable_step')).scalar_one()is not None
    assert calls.count('write.execute')==1
    record=store.load('RESUME');assert record['result_envelope']['runtime_result']['status']=='COMPLETED'
    with factory()as s:
        raw=s.execute(text('SELECT body FROM ae_native_primary_run')).scalars().all();assert len(raw)==2 and all(b'NEX-NSL-RUNTIME-RESULT'not in b for b in raw)
        assert s.execute(text('SELECT count(*) FROM ae_step_result')).scalar_one()==1

@pytest.mark.parametrize('environment',['production','staging_live',None,''])
def test_native_worker_rejects_other_environments_before_claim(environment):
    with pytest.raises(NativePrimaryError):NativePrimaryWorker(environment=environment,tenant_id='t',jobs=None,engine=None,resolve_service=None)
