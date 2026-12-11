"""Worker configuration/port guards reject before starting an execution."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
import pytest
from nex_nsl_primary_host import NativePrimaryError
from nex_ae_api.nsl_native_primary_worker import NativePrimaryService,NativePrimaryWorker
from nex_ae_api.nsl_native_primary_store import PROFILE
from test_ae_r15_s01_store import seed
from test_ae_r15_s01_worker import setup

def service(**changed):
    cases,_,binding,store,*_=setup()
    kw=dict(environment='test',executable='unit',expected_binary_sha256='unit',admission_sha256=binding['admission_sha256'],store=store,frame_factory=lambda _:deepcopy(cases[0]['frame']),dispatch=lambda *_:None)
    return NativePrimaryService(**(kw|changed))

@pytest.mark.parametrize('changed',[dict(environment='production'),dict(admission_sha256='bad'),dict(compare=True),dict(compare=1)])
def test_service_configuration_guards(changed):
    with pytest.raises(NativePrimaryError):service(**changed)

@pytest.mark.parametrize('kind',['phase','resume','binding'])
def test_service_prepare_guards(kind):
    s=service()
    if kind=='binding':s.store.binding['package_hash']='bad'
    with pytest.raises(NativePrimaryError):s.prepare('WRITE'if kind=='phase'else'RESUME'if kind=='resume'else'SUSPEND')

@pytest.mark.parametrize('method',['snapshot.put','snapshot.get','result.store'])
def test_disabled_or_wrong_phase_ports_are_rejected(method,monkeypatch):
    import nex_ae_api.nsl_native_primary_worker as module
    s=service()
    async def execute(**kw):return kw['dispatch'](method,dict(phase='READ'),None)
    monkeypatch.setattr(module,'execute_primary',execute)
    with pytest.raises(NativePrimaryError):s.execute(dict(action='SUSPEND'))

def test_service_requires_returned_result_to_equal_durable_result(monkeypatch):
    import nex_ae_api.nsl_native_primary_worker as module
    async def execute(**_):return dict(transport='OK',result=dict(status='EXECUTED',execution={}))
    monkeypatch.setattr(module,'execute_primary',execute)
    with pytest.raises(NativePrimaryError):service().execute(dict(action='READ'))

@pytest.mark.parametrize('kind',['profile','assignment','delivery_missing','delivery_type','service','binding'])
def test_worker_cannot_resolve_unadmitted_service_or_delivery(kind):
    s=service();worker=NativePrimaryWorker(environment='test',tenant_id=s.store.binding['tenant_id'],jobs=None,engine=None,resolve_service=lambda *_:s,resolve_delivery=(lambda *_:None)if kind=='delivery_type'else None)
    assert worker.backend_profiles==(PROFILE,)
    if kind=='profile':
        with pytest.raises(NativePrimaryError):worker.claim_next(supported_backend_profiles=('PYTHON',))
        return
    if kind=='service':worker.resolve=lambda *_:None
    job=dict(payload=dict(native_action='DELIVER_STORED_RESULT'if kind.startswith('delivery')else'READ'),executable_step_id=s.store.binding['executable_step_id'])
    assignment=SimpleNamespace(tenant_id='other'if kind=='assignment'else worker.tenant,executor_kind='LOCAL_SKILL',backend_profile=PROFILE,claim=SimpleNamespace(job=job,attempt={}))
    with pytest.raises(NativePrimaryError):worker(assignment)

def test_service_transport_refusal_and_enabled_observation_ports(monkeypatch):
    import nex_ae_api.nsl_native_primary_worker as module
    s=service();s.compare=True;s.snapshots=SimpleNamespace(put=lambda _:None,get=lambda _:None,store=s.store)
    async def execute(**kw):
        for method in ('snapshot.put','snapshot.get'):assert kw['dispatch'](method,{},None)is None
        return dict(transport='INVALID',result=None)
    monkeypatch.setattr(module,'execute_primary',execute)
    assert s.prepare('SUSPEND')['compare']
    with pytest.raises(NativePrimaryError):s.execute(dict(action='SUSPEND'))

@pytest.mark.parametrize('fault',['none','raise'])
def test_execution_failure_is_fenced_without_fallback_or_retry(fault):
    from sqlalchemy import text
    from datetime import UTC,datetime
    from uuid import uuid4
    from hashlib import sha256
    from nex_nsl_read_transport import canonical
    s=service();queue=__import__('nex_ae_api.runtime_jobs',fromlist=['SqlAlchemyRuntimeJobQueue']).SqlAlchemyRuntimeJobQueue(s.store.sessions)
    def failure(*_):raise ConnectionError('injected before result storage')
    s.execute=failure
    if fault=='raise':s.store.delivery_fault=failure
    b=s.store.binding;stamp=datetime.now(UTC).isoformat();id=str(uuid4())
    queue.enqueue_unique(tenant_id=b['tenant_id'],runtime_job_id=id,job_type='CONTINUE_EXECUTION',execution_id=b['agent_execution_id'],executable_step_id=b['executable_step_id'],dedup_key=id,run_after=stamp,payload=dict(native_action='SUSPEND',native_binding_hash=sha256(canonical(b)).hexdigest()),correlation_id='unit-failure',now=stamp)
    w=NativePrimaryWorker(environment='test',tenant_id=b['tenant_id'],jobs=queue,engine=None,resolve_service=lambda *_:s)
    with pytest.raises(NativePrimaryError):w.run_once()
    with s.store.sessions()as session:assert session.execute(text('SELECT state FROM ae_executable_step')).scalar_one()=='BLOCKED'
    assert queue.get(b['tenant_id'],id)['state']=='FAILED'

def test_comparison_report_storage_failure_preserves_both_native_primary_results(monkeypatch):
    from test_ae_r15_s01_worker import test_actual_native_worker_waits_resumes_and_persists_real_result_without_python_label as actual
    original=NativePrimaryService.__init__;calls=[]
    def inject(self,**kw):
        original(self,**kw)
        self.observer=lambda *_:dict(status='ERROR',phase='SUSPEND')
        def unavailable(*_):calls.append(1);raise ConnectionError('observational report storage unavailable')
        self.store.observation=unavailable
    monkeypatch.setattr(NativePrimaryService,'__init__',inject)
    actual(monkeypatch)
    assert len(calls)==2
