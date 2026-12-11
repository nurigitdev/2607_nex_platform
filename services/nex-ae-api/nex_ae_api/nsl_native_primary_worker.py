"""Explicit native dev/test Worker; ordinary Python routing is untouched."""
from __future__ import annotations
import asyncio
from copy import deepcopy
from datetime import UTC,datetime
from hashlib import sha256
from sqlalchemy import text
from nex_nsl_primary_host import execute_primary,NativePrimaryError
from nex_nsl_read_transport import canonical
from .agent_runtime_worker import AgentRuntimeAssignment
from .multi_step_engine import StepTerminalOutcome
from .nsl_native_primary_store import PROFILE

def now():return datetime.now(UTC).isoformat().replace('+00:00','Z')

class NativePrimaryService:
    """Trusted host composition, never selected by NSL Job fields."""
    def __init__(self,*,environment,executable,expected_binary_sha256,admission_sha256,store,frame_factory,dispatch,prepare_resume=None,provider_dispatched=lambda:False,compare=False,snapshots=None,observer=None):
        if environment not in ('local_mock','test'):
            raise NativePrimaryError('$.environment')
        if admission_sha256!=store.binding['admission_sha256']:
            raise NativePrimaryError('$.admission.binding')
        if type(compare)is not bool or(compare and(snapshots is None or snapshots.store is not store)):
            raise NativePrimaryError('$.comparison.configuration')
        self.compare=compare;self.snapshots=snapshots;self.observer=observer
        self.environment=environment;self.executable=executable;self.expected=expected_binary_sha256;self.store=store;self.frame_factory=frame_factory;self.delegate=dispatch;self.prepare_resume=prepare_resume;self.provider_dispatched=provider_dispatched
    def prepare(self,phase):
        self.store.authorize()
        if phase not in ('READ','SUSPEND','RESUME')or(self.environment!='test'and phase!='READ'):
            raise NativePrimaryError('$.phase')
        self.resume=None
        if phase=='RESUME':
            if self.prepare_resume is None:
                raise NativePrimaryError('$.resume.configuration')
            self.resume=self.prepare_resume()
        frame=deepcopy(self.frame_factory(phase));frame['format']='NEX-NSL-DEV-TEST-PRIMARY-INPUT';frame['action']=phase
        if self.compare:
            frame['compare']=True
        b=self.store.binding;j=frame['job']
        if j['execution_id']!=b['execution_id']or j['skill_id']!=b['skill_id']or j['skill_version']!=b['skill_version']or j['expected_semantic_hash']!=b['semantic_hash']or frame['artifact']['package_hash']!=b['package_hash']or frame['business_operation_id']!=b['business_operation_id']or j['principal']['tenant_id']!=b['tenant_id']or j['principal']['subject_id']!=b['subject_id']or sha256(canonical(j['inputs'])).hexdigest()!=b['input_hash']:
            raise NativePrimaryError('$.job.binding')
        return frame
    def execute(self,frame):
        phase=frame['action']
        def dispatch(method,value,cancel):
            if method=='snapshot.put':
                if not self.compare:
                    raise NativePrimaryError('$.snapshot.disabled')
                return self.snapshots.put(value)
            if method=='snapshot.get':
                if not self.compare:
                    raise NativePrimaryError('$.snapshot.disabled')
                return self.snapshots.get(value)
            if method=='snapshot.job':
                return self.store.snapshot(value)
            if method=='progress':
                return self.store.progress(value)
            if method=='result.store':
                if value.get('phase')!=phase:
                    raise NativePrimaryError('$.result.phase')
                return self.store.result(value)
            if method=='resume'and self.resume is not None:
                value=self.resume;self.resume=None;return value
            return self.delegate(method,value,cancel)
        observed=asyncio.run(execute_primary(environment=self.environment,document=frame,executable=self.executable,expected_binary_sha256=self.expected,dispatch=dispatch))
        if observed['transport']!='OK'or observed['result']['status']!='EXECUTED':
            raise NativePrimaryError('$.native.execution')
        execution=observed['result']['execution'];stored=self.store.load(phase)
        if stored!=execution:
            raise NativePrimaryError('$.native.durable_result')
        return execution

class NativePrimaryWorker:
    def __init__(self,*,environment,tenant_id,jobs,engine,resolve_service,resolve_delivery=None,worker_id='native-dev-test-worker',clock=now):
        if environment not in ('local_mock','test'):
            raise NativePrimaryError('$.environment')
        self.environment=environment;self.tenant=tenant_id;self.jobs=jobs;self.engine=engine;self.resolve=resolve_service;self.resolve_delivery=resolve_delivery;self.worker_id=worker_id;self.clock=clock
    @property
    def backend_profiles(self):return(PROFILE,)
    def claim_next(self,*,worker_id=None,supported_executor_kinds=('LOCAL_SKILL',),supported_backend_profiles=(PROFILE,),lease_seconds=120,observed_at=None):
        if tuple(supported_executor_kinds)!=('LOCAL_SKILL',)or tuple(supported_backend_profiles)!=(PROFILE,):
            raise NativePrimaryError('$.worker.profile')
        claim=self.jobs.claim_capability_aware(tenant_id=self.tenant,worker_id=worker_id or self.worker_id,supported_executor_kinds=('LOCAL_SKILL',),supported_backend_profiles=(PROFILE,),lease_seconds=lease_seconds,now=observed_at or self.clock())
        return None if claim is None else AgentRuntimeAssignment(self.tenant,'LOCAL_SKILL',PROFILE,claim)
    def __call__(self,assignment):
        if assignment.tenant_id!=self.tenant or assignment.executor_kind!='LOCAL_SKILL'or assignment.backend_profile!=PROFILE:
            raise NativePrimaryError('$.worker.assignment')
        claim=assignment.claim;job=claim.job;attempt=claim.attempt
        if job['payload'].get('native_action')=='DELIVER_STORED_RESULT':
            from .nsl_native_primary_delivery import NativeResultDelivery
            if self.resolve_delivery is None:
                raise NativePrimaryError('$.delivery.configuration')
            delivery=self.resolve_delivery(self.tenant,job['executable_step_id'])
            if not isinstance(delivery,NativeResultDelivery)or delivery.environment!=self.environment:
                raise NativePrimaryError('$.delivery.configuration')
            return delivery.recover(claim)
        service=self.resolve(self.tenant,job['executable_step_id'])
        if not isinstance(service,NativePrimaryService)or service.environment!=self.environment:
            raise NativePrimaryError('$.worker.service')
        phase=job['payload'].get('native_action');binding_hash=sha256(canonical(service.store.binding)).hexdigest()
        if job['payload'].get('native_binding_hash')!=binding_hash:
            raise NativePrimaryError('$.worker.binding')
        frame=service.prepare(phase)
        started=self.clock();service.store.start(claim,phase,started)
        try:execution=service.execute(frame)
        except Exception as failure:
            state='RECONCILIATION_REQUIRED'if service.provider_dispatched()else'BLOCKED'
            try:
                retained=service.store.delivery_fault(phase,getattr(failure,'path','$.native.execution'))
                if retained is not None:
                    state=retained
            except Exception:pass
            with service.store.sessions()as s,s.begin():
                service.store._lock(s)
                s.execute(text("UPDATE ae_executable_step SET state=:state,version=version+1,updated_at=:now WHERE tenant_id=:tenant AND executable_step_id=:step AND state='RUNNING'"),dict(tenant=self.tenant,step=job['executable_step_id'],state=state,now=self.clock()))
                s.execute(text("UPDATE ae_agent_execution SET state=:state,version=version+1,updated_at=:now WHERE tenant_id=:tenant AND agent_execution_id=:agent AND state='RUNNING'"),dict(tenant=self.tenant,agent=job['execution_id'],state=state,now=self.clock()))
            self.jobs.fail(tenant_id=self.tenant,runtime_job_id=job['runtime_job_id'],worker_id=attempt['worker_id'],lease_token=attempt['lease_token'],error_ref='ae.native_primary.execution_failed',retry_disposition_ref='DO_NOT_RETRY',now=self.clock())
            raise NativePrimaryError('$.worker.execution')from None
        state=service.store.handoff(phase,self.clock())
        result_ref='AE:NATIVE_RESULT:'+service.store.binding['execution_id']+':'+phase
        result_hash=sha256(canonical(execution)).hexdigest()
        if state not in ('WAITING','RECONCILIATION_REQUIRED'):
            service.store.terminal(claim,phase,started,self.clock())
        finished=self.jobs.complete(tenant_id=self.tenant,runtime_job_id=job['runtime_job_id'],worker_id=attempt['worker_id'],lease_token=attempt['lease_token'],now=self.clock())
        comparison_ref=None;comparison_status='DISABLED'
        if service.observer is not None:
            try:report=service.observer(frame,execution)
            except Exception:report=dict(status='ERROR',phase=phase,path='$.shadow.compare',live_read_calls=0,live_write_calls=0)
            comparison_status=report.get('status','ERROR')
            try:comparison_ref=service.store.observation(phase,report)
            except Exception:comparison_status='ERROR'
        return dict(comparison_status=comparison_status,comparison_ref=comparison_ref,backend_profile=PROFILE,disposition=state,runtime_job_state=finished['state'],native_result_ref=result_ref,native_result_hash='sha256:'+result_hash,native_wait_ref=service.store.wait_ref()if state=='WAITING'else None,content_included=False,automatic_write_retries=0)
    def run_once(self):
        assignment=self.claim_next()
        return None if assignment is None else self(assignment)
