"""Real PostgreSQL/OA/WC/EOS protected-test assembly and explicitly scoped cleanup."""
from contextlib import contextmanager
from datetime import UTC,datetime,timedelta
from pathlib import Path
from types import SimpleNamespace
import asyncio,json,os,sys
from uuid import uuid4
from sqlalchemy import create_engine,text
from sqlalchemy.orm import sessionmaker
from nex_oa.memberships import SqlAlchemyOaTenantMembershipRegistry
from nex_oa.authorization_repository import SqlAlchemyOaAuthorizationRepository
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.authorization_service import OaAuthorizationService
from nex_wc.approvals import SqlAlchemyApprovalWorkItemRepository,ApprovalWorkItemService,ApprovalDecisionService,ApprovalDecisionAuthorizer
from nex_ae_api.nsl_native_state import NativeControlledStateStore
from nex_ae_api.nsl_native_test_schema import install_native_test_schema,SCHEMA_SHA256
from nex_ae_api.nsl_approval_requests import SqlAlchemyProtectedApprovalRequestStore
from nex_ae_api.nsl_idempotency import SqlAlchemyNslIdempotencyEvidencePort
from nex_ae_api.nsl_write_evidence import SqlAlchemyNslWriteEvidencePort
from nex_ae_api.nsl_runtime_policy import PlatformRuntimePolicyAdapter
from nex_nsl_protected_write_ports import NativeProtectedPorts,validate_checkpoint,validate_outcome
from nex_nsl_protected_write_host import execute_protected_write,digest
from nex_nsl_read_transport import canonical
from nex_nsl_write_observation import wire
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from nsl.core import STRING,ValueEnvelope,CommitState
from nsl.validation import BusinessPreconditionMechanism
from nsl.tools import ToolResultEnvelope,tool_result_hash
from r15_primary_support import ROOT,BINARY,case
from r14_write_shadow_support import public_api

SCOPES=['nsl:skill:execute','nsl:prepare:command','approval:decide','finance:voucher:write','finance:voucher-draft:create','project:application:create','project:application:submit','project:application:request-approval','project:application:read','project:project:create','project:project:read','project:project:admin','project:membership:manage']

class CurrentOa:
    def __init__(self,sessions):
        repo=SqlAlchemyOaAuthorizationRepository(sessions);self.repository=repo;self.registry=SqlAlchemyOaTenantMembershipRegistry(sessions);self.service=OaAuthorizationService(repo,OaEffectiveAuthorizationResolver(repo),self.registry)
    def effective_authorization(self,**kw):
        result=self.service.effective_authorization(**kw)['authorization'];return result|dict(active=True)

class PolicySource:
    def __init__(self,oa,scope,contract):self.oa=oa;self.scope=scope;self.contract=contract
    def resolve(self,q):
        auth=self.oa.effective_authorization(tenant_id=q.tenant_id,subject_id=q.subject_id);now=datetime.now(UTC)
        allowed=self.scope in auth['scopes']and q.tool_id==self.contract.tool_id
        d=dict(tenant_id=q.tenant_id,agent_execution_id=q.business_operation_id,executable_step_id=q.write_node_id,business_operation_id=q.business_operation_id,actor_ref=q.subject_id,agent_ref='protected-native-test',org_scope_refs=[],project_ref='protected-project-scope',resource_refs=[q.tool_id],capability='WRITE',operation_class=self.contract.operation_kind.value,data_classification='INTERNAL',typed_parameters={},business_object_type='PROTECTED_TEST_OPERATION')
        d['operation_fingerprint']=semantic_sha256_hash_ref(d);h=semantic_sha256_hash_ref(dict(descriptor=d,authorization=auth))
        return dict(tenant_id=q.tenant_id,business_operation_id=q.business_operation_id,oa_decision_ref='oa-revision:'+auth['revision_hash'],oa_allowed=allowed,protected_operation=d,operation_trust_decision=dict(decision='ALLOW'if allowed else'DENY',decision_mode='RULE_EVALUATED',assurance_level='HIGH',operation_fingerprint=d['operation_fingerprint'],rule_set_ref='policy:protected-native-test',rule_set_version='1',facts_hash=semantic_sha256_hash_ref(auth),proof_ref='oa:'+auth['revision_hash'],reason_code=None,decision_hash=h,evaluated_at=now.isoformat(),expires_at=(now+timedelta(minutes=2)).isoformat()),required_assurance_level='HIGH')


from copy import deepcopy
import secrets
from hashlib import sha256
from nex_ae_api.nsl_native_primary_store import NativePrimaryStore,PROFILE
from nex_ae_api.nsl_native_primary_snapshots import NativeReplaySnapshots
from nex_nsl_primary_snapshot_validation import validate_put,validate_record,authorize_read
from nex_ae_api.nsl_native_primary_worker import NativePrimaryService,NativePrimaryWorker
from nex_ae_api.nsl_native_primary_delivery import NativeResultDelivery
from nex_nsl_primary_validation import delivery_progress
from nex_ae_api.runtime_jobs import SqlAlchemyRuntimeJobQueue
from nex_ae_api.multi_step_engine import SqlAlchemyMultiStepEngine
from nex_nsl_primary_validation import validate_execution,validate_progress,validate_snapshot,worker_state
from nex_nsl_primary_host import NativePrimaryError
from nex_nsl_primary_shadow import PythonReplayObserver
from r15_primary_planning_support import native_plan
from r14_protected_environment import Assembly as PriorAssembly
class Assembly:
    def __init__(self,env,*,payload,tool_id,scope,provider,verification,operation='CREATE',verify=True,result_type=None,business=None,read_only=False,language='0.2'):
        self.timeline={};self.transcript=[];self.frames=[];self.env=env;auth=env.oa.effective_authorization(tenant_id=env.tenant,subject_id=env.subject)
        self.case=case(payload=payload,tool_id=tool_id,scope=scope,tenant=env.tenant,subject=env.subject,authorization=auth,operation=operation,verify=verify,result_type=result_type,business=business,read_only=read_only,language=language)
        frame=self.case['frame'];self.execution=frame['job']['execution_id'];self.business=frame['business_operation_id'];api=public_api()
        self.state=NativeControlledStateStore(env.sessions['ae'],tenant_id=env.tenant,execution_id=self.execution,business_operation_id=self.business,validate_checkpoint=validate_checkpoint,validate_outcome=validate_outcome)
        self.wc=SqlAlchemyApprovalWorkItemRepository(env.sessions['wc']);self.policy=PlatformRuntimePolicyAdapter(authorization_source=PolicySource(env.oa,scope,self.case['contract']),public_api=api)
        self.ports=NativeProtectedPorts(state=self.state,protected_requests=SqlAlchemyProtectedApprovalRequestStore(env.sessions['ae']),wc_repository=self.wc,wc_service=ApprovalWorkItemService(self.wc),policy=self.policy,idempotency=SqlAlchemyNslIdempotencyEvidencePort(env.sessions['ae'],public_api=api),requested=SqlAlchemyNslWriteEvidencePort(env.sessions['ae'],public_api=api),provider=provider,verification=verification,current_authorization=env.oa,assert_environment=env.assert_environment,control_source=self.controls,artifact_bindings=dict(skill_id=frame['job']['skill_id'],skill_version=frame['job']['skill_version'],semantic_hash=frame['job']['expected_semantic_hash'],package_hash=digest(bytes.fromhex(frame['package_hex'])),**{key+'_hash':digest(canonical(frame[key]))for key in ('artifact','catalog','verification_keys','trust_profile')}),tenant_id=env.tenant,execution_id=self.execution,business_operation_id=self.business,subject_id=env.subject,approver_id=env.approver,skill=self.case['compiled'].skill,catalog=self.case['catalog'])

        def authority():
            env.assert_environment()
            auth=env.oa.effective_authorization(tenant_id=env.tenant,subject_id=env.subject)
            if 'nsl:skill:execute' not in auth['scopes']:raise NativePrimaryError('$.current_authority')
        admitted=None
        if os.environ.get('NEX_R15_PRIMARY_ADMISSION_CONFIG'):
            from nex_nsl_primary_admission import load_native_primary
            config=json.loads(Path(os.environ['NEX_R15_PRIMARY_ADMISSION_CONFIG']).read_bytes())
            admitted=load_native_primary(environment='test',**config)
            assert admitted.executable.resolve()==BINARY.resolve()
        pins={}if admitted is None else dict(host_admission=admitted.admission_sha256,producer=admitted.source_commit)
        self.planning=native_plan(env,self.case,authorize=authority,**pins)
        p=self.planning['compiled'];step=p['steps'][0];j=frame['job']
        binding=dict(tenant_id=env.tenant,execution_id=self.execution,agent_execution_id=p['execution_id'],executable_plan_id=p['executable_plan_id'],executable_step_id=step['executable_step_id'],business_operation_id=self.business,skill_id=j['skill_id'],skill_version=j['skill_version'],semantic_hash=j['expected_semantic_hash'],package_hash=frame['artifact']['package_hash'],admission_sha256=self.planning['admission'].descriptor['host_admission_sha256'],subject_id=env.subject,input_hash=sha256(canonical(j['inputs'])).hexdigest(),step_contract_hash=step['step_contract_hash'],backend_profile=PROFILE)
        self.store=NativePrimaryStore(env.sessions['ae'],binding=binding,key=secrets.token_bytes(32),authorize=authority,validate_progress=validate_progress,validate_execution=validate_execution,validate_snapshot=validate_snapshot,worker_state=worker_state);self.store.bind()
        self.jobs=SqlAlchemyRuntimeJobQueue(env.sessions['ae']);self.engine=SqlAlchemyMultiStepEngine(env.sessions['ae'],self.jobs)
        def current_principal():
            current=env.oa.effective_authorization(tenant_id=env.tenant,subject_id=env.subject)
            return dict(tenant_id=env.tenant,subject_id=env.subject,actor_type='USER',roles=list(current['roles']),scopes=list(current['scopes']),auth_context_ref='oa-revision:'+current['revision_hash'],verification='VERIFIED',on_behalf_of=None)
        self.snapshots=NativeReplaySnapshots(self.store,data_policy=frame['job']['data_policy'],current_principal=current_principal,validate_put=validate_put,validate_record=validate_record,authorize_read=authorize_read)
        self.service=NativePrimaryService(environment='test',executable=BINARY,expected_binary_sha256=digest(BINARY.read_bytes()),admission_sha256=binding['admission_sha256'],store=self.store,frame_factory=self.frame,dispatch=self.dispatch,prepare_resume=lambda:self.dispatch('resume',None,None),provider_dispatched=lambda:'write.execute'in self.ports.calls,compare=True,snapshots=self.snapshots,observer=PythonReplayObserver(snapshots=self.snapshots,nso_bytes=self.case['compiled'].nso_bytes,catalog_document=frame['catalog']))
        self.delivery=NativeResultDelivery(environment='test',store=self.store,admission_sha256=binding['admission_sha256'],current_principal=current_principal,authorize_read=authorize_read,validate_plan=self.planning['admission'].validate_compiled,terminal_progress=delivery_progress)
        self.worker=NativePrimaryWorker(environment='test',tenant_id=env.tenant,jobs=self.jobs,engine=self.engine,resolve_service=lambda *_:self.service,resolve_delivery=lambda *_:self.delivery)
        if admitted is not None:
            from nex_ae_api.nsl_native_primary_composition import compose_native_primary
            self.worker,self.delivery=compose_native_primary(environment='test',admission=admitted,planning=self.planning['admission'],store=self.store,snapshots=self.snapshots,nso_bytes=self.case['compiled'].nso_bytes,catalog=frame['catalog'],frame_factory=self.frame,dispatch=self.dispatch,prepare_resume=lambda:self.dispatch('resume',None,None),provider_dispatched=lambda:'write.execute'in self.ports.calls,jobs=self.jobs,engine=self.engine,clock=lambda:datetime.now(UTC))
            self.service=self.worker.resolve(None)

    controls=PriorAssembly.controls
    dispatch=PriorAssembly.dispatch
    approve=PriorAssembly.approve
    def frame(self,action):
        auth=self.env.oa.effective_authorization(tenant_id=self.env.tenant,subject_id=self.env.subject)
        context=deepcopy(self.case['context_projection']);context['verified_principal'].update(roles=list(auth['roles']),scopes=list(auth['scopes']),auth_context_ref='oa-revision:'+auth['revision_hash'])
        from r14_read_shadow_support import rehash
        from nex_ae_api.nsl_read_backends import build_v01_skill_execution_job
        rehash(context,'projection_hash');request=self.case['request']|dict(context_projection_hash=context['projection_hash'])
        job=build_v01_skill_execution_job(request=request,context_projection=context,artifact=self.case['frame']['artifact']);job['execution_id']=self.execution
        frame=self.case['frame']|dict(job=job,action=action,now=datetime.now(UTC).isoformat());self.timeline['input_now']=frame['now'];self.frames.append(json.loads(canonical(frame)))
        return frame
    def run(self,action):
        stamp=datetime.now(UTC).isoformat();b=self.store.binding
        self.jobs.enqueue_unique(tenant_id=b['tenant_id'],runtime_job_id=str(uuid4()),job_type='RESUME_EXECUTION'if action=='RESUME'else'START_EXECUTION',execution_id=b['agent_execution_id'],executable_step_id=b['executable_step_id'],wait_id=self.store.wait_ref()if action=='RESUME'else None,dedup_key='native:'+self.execution+':'+action,run_after=stamp,payload=dict(native_action=action,native_binding_hash=sha256(canonical(b)).hexdigest()),correlation_id=self.execution,now=stamp)
        return self.worker.run_once()
