"""Synthetic host tests with real admitted Python models, not live acceptance."""
from copy import deepcopy
from dataclasses import replace
from datetime import UTC,datetime,timedelta
import json
from pathlib import Path
from types import SimpleNamespace

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from nsl.adapters.ed25519 import Ed25519PackageSigner
from nsl.api import SkillExecutionJob
from nsl.approval import ApprovalEvidence,ApprovalEvidenceValidator,ApprovalResumeBindings,RecordedApprovalClock
from nsl.audit import InMemoryAuditSink
from nsl.checkpoints import CheckpointCoordinator
from nsl.cli_config import load_tool_catalog_document
from nsl.compiler import NslCompiler
from nsl.core import ApprovalDecision,ApprovalStatus,ValueEnvelope,DataClassification
from nsl.idempotency import IdempotencyReservation,IdempotencyDisposition,ProviderIdempotencyEvidence
from nsl.nsp import NspBuilder
from nsl.preflight import ExecutionTrustProfile
from nsl.runtime import RuntimeEngine
from nsl.runtime_models import ValidationSummary
from nsl.security import RuntimeEnvironment
from nsl.tools import MockToolExecutor
from nsl.validation import BusinessPreconditionEvidence,BusinessPreconditionMechanism,PreWriteEvidence,PolicyDecision,PolicyEffect,WriteContractEvidence
from nsl.write_execution import WriteRequestedReceipt,WriteOutcomeIdentity,WriteCommitted,WriteResultEnvelope,WriteNotCommitted,WriteCommitUnknown
from nex_ae_api.nsl_v02_public_api import NslV02PublicApiAdapter,NSL_V02_REQUIRED_PUBLIC_SYMBOLS
from nex_ae_api.nsl_controlled_write_integration import NslControlledWriteRequest
from nex_ae_api.nsl_write_shadow import controlled_write_with_observation
from nex_ae_api.nsl_read_backends import build_v01_skill_execution_job
from r14_read_shadow_support import fixture as read_fixture,rehash

ROOT=Path(__file__).resolve().parents[1]
NOW=datetime(2026,10,22,13,tzinfo=UTC)
HASH='sha256:'+'a'*64


def fixture(*,operation='CREATE',check_fail=False):
    case=read_fixture(); primitive=dict(kind='primitive',name='Int')
    read=case['catalog_document']['tools'][0]
    write=dict(tool_id='TEST.WRITE',version='1.0.0',capability='WRITE',inputs=[dict(name='x',type=primitive)],output=primitive,
        required_scope='write',output_classification='INTERNAL',risk='WRITE',operation_kind=operation,risk_level='R3',
        timeout_ms=1000,write_semantics=dict(side_effect=True,atomicity='ATOMIC',approval=dict(required=True),preconditions=dict(supported=True),
            idempotency=dict(required=True,scope='TOOL_AND_TENANT',retention='PROVIDER_DEFINED',duplicate_behavior='RETURN_ORIGINAL_RESULT',payload_conflict_behavior='IDEMPOTENCY_CONFLICT'),commit=dict(confirmation='EXPLICIT')))
    catalog=dict(tools=[read,write]); compiled=NslCompiler(load_tool_catalog_document(catalog)).compile(f'''language NSL "0.2";
skill TEST.WRITE_SHADOW {{version "1.0.0"; risk WRITE;
requires {{tool TEST.READ version "1.0.0";tool TEST.WRITE version "1.0.0";}}
limits {{tool_calls 3;loop_iterations 2;emitted_rows 2;collection_size 10;}}
input {{n:Int classification INTERNAL;}} output {{value:Int classification INTERNAL;}}
let v=read TEST.READ(x:n);
check READY {{assert v > {100 if check_fail else 0};severity ERROR;on_fail STOP;message "Value must be positive";}}
approve WRITE_APPROVAL {{message "Apply value?";}}
let result=write TEST.WRITE(x=v) approved_by WRITE_APPROVAL;
emit {{value:result;}} }}''')
    key=Ed25519PrivateKey.generate(); signer=Ed25519PackageSigner('r14-write-fixture',key.private_bytes_raw()); package=NspBuilder().build([compiled.nso_bytes],signer)
    artifact=case['artifact'];artifact.update(skill_id=compiled.skill.skill_id,skill_version=compiled.skill.skill_version,
        skill_semantic_hash=compiled.semantic_hash,package_hash=package.package_hash,package_id='nsp:'+package.package_hash.removeprefix('sha256:'),
        signing_key_id=signer.key_id,backend_artifact_handle='nsp+sha256://'+package.package_hash.removeprefix('sha256:')+'/TEST.WRITE_SHADOW@1.0.0')
    artifact['trust_evidence'].update(verified_at=(NOW-timedelta(seconds=1)).isoformat().replace('+00:00','Z'));rehash(artifact['trust_evidence'],'evidence_hash');rehash(artifact,'artifact_hash')
    case['context_projection']['verified_principal']['scopes'].append('write');rehash(case['context_projection'],'projection_hash')
    case['request'].update(skill_id=compiled.skill.skill_id,expected_semantic_hash=compiled.semantic_hash,context_projection_hash=case['context_projection']['projection_hash'])
    profile=ExecutionTrustProfile.production(tenant_id='tenant-a',trust_policy_id=artifact['trust_evidence']['trust_policy_id'],
        expected_package_id='nsp:'+package.package_hash,expected_artifact_hash="sha256:"+__import__("hashlib").sha256(compiled.nso_bytes).hexdigest(),expected_semantic_hash=compiled.semantic_hash,
        trusted_publisher_ids=frozenset((artifact['publisher_id'],)),trusted_signing_key_ids=frozenset((signer.key_id,)),max_trust_age_seconds=60)
    case.update(package=package.data,catalog_document=catalog,verification_keys={signer.key_id:key.public_key().public_bytes_raw()},trust_profile=profile,business_operation_id='business-write-shadow')
    return case


def public_api():
    import nsl.api as api
    symbols=tuple(getattr(api,k) for k in NSL_V02_REQUIRED_PUBLIC_SYMBOLS)
    return NslV02PublicApiAdapter(*symbols[:30],HASH,HASH,*symbols[30:])


class PrimaryPorts:
    def __init__(self,*,effect=PolicyEffect.ALLOW,disposition=IdempotencyDisposition.CREATED,outcome='COMMITTED'):
        self.effect=effect;self.disposition=disposition;self.outcome=outcome;self.write_calls=0;self.reserve_calls=0;self.requested=[];self.result=None
    def authorize_write(self,q):
        return PolicyDecision(decision_id='policy-decision',policy_id='policy',policy_version='1',effect=self.effect,
            tenant_id=q.tenant_id,subject_id=q.subject_id,action=q.action,tool_id=q.tool_id,risk_level=q.risk_level,
            business_operation_id=q.business_operation_id,write_node_id=q.write_node_id,write_intent_hash=q.write_intent_hash,evidence_ref='policy-evidence',evaluated_at=NOW,expires_at=NOW+timedelta(seconds=30))
    async def reserve(self,e):
        self.reserve_calls+=1
        return IdempotencyReservation(self.disposition,e,business_result_ref='result-original' if self.outcome=='REUSED' else None)
    async def record_requested(self,r):
        self.requested.append(r);return WriteRequestedReceipt(r.record_hash,'durable-request',r.requested_at,True)
    async def execute(self,r):
        self.write_calls+=1;identity=WriteOutcomeIdentity.from_request(r)
        if self.outcome=='COMMITTED': self.result=WriteCommitted(WriteResultEnvelope(identity,ValueEnvelope.complete(7,r.arguments['x'].type_info,DataClassification.INTERNAL),'business-result',None,NOW))
        elif self.outcome=='NOT_COMMITTED':self.result=WriteNotCommitted(identity,'DENIED','Provider rejected')
        else:self.result=WriteCommitUnknown(identity,'UNCERTAIN','Provider outcome uncertain')
        return self.result
    async def read(self,_): raise AssertionError('No verification contract was declared')


async def primary(case,recorder,ports,*,approval_valid=True,approval_expired=False,proof_change=None,capture=None,read_handler=None):
    from nsl.core import RiskLevel
    job=SkillExecutionJob.from_data(build_v01_skill_execution_job(request=case['request'],context_projection=case['context_projection'],artifact=case['artifact']))
    request=replace(job.to_runtime_request(),business_operation_id=case['business_operation_id'])
    catalog=load_tool_catalog_document(case['catalog_document'])
    from nsl.nsp_verification import NspVerifier,NspVerificationPolicy
    from nsl.adapters.ed25519 import Ed25519TrustStore
    verified=NspVerifier(policy=NspVerificationPolicy(RuntimeEnvironment.PRODUCTION),signature_verifier=Ed25519TrustStore(case['verification_keys'])).verify(case['package'])
    skill=verified.skills[0].skill
    tools=recorder.read_port(MockToolExecutor(catalog,{'TEST.READ':read_handler or (lambda x:7)}),catalog)
    runtime=recorder.runtime_engine(RuntimeEngine(catalog));prefix=await runtime.execute_controlled_prefix(skill,request,tools,InMemoryAuditSink())
    if prefix.checkpoint is None:return prefix.result
    context=CheckpointCoordinator().restore(prefix.checkpoint,skill,request)
    intent=await runtime.prepare_controlled_write_intent(context,tools);contract=catalog.resolve('TEST.WRITE','1.0.0')
    proof=ApprovalEvidence(tenant_id='tenant-a',execution_id=request.execution_id,business_operation_id=request.business_operation_id,
        approval_id=intent.approval_id,approval_request_id='approval-request-write-shadow',skill_semantic_hash=skill.semantic_hash,
        decision=ApprovalDecision.APPROVED,approver_id='approver',decided_at=NOW-timedelta(seconds=10),expires_at=NOW if approval_expired else NOW+timedelta(minutes=1),payload_hash=intent.payload_hash,write_intent_hash=intent.write_intent_hash,evidence_integrity='verified-primary-proof')
    if proof_change:proof=replace(proof,**proof_change)
    class Verifier:
        def verify(self,e):return approval_valid and e.evidence_integrity=='verified-primary-proof'
    binding=ApprovalResumeBindings(tenant_id='tenant-a',execution_id=request.execution_id,business_operation_id=request.business_operation_id,
        approval_id=intent.approval_id,approval_request_id='approval-request-write-shadow',skill_semantic_hash=skill.semantic_hash,payload_hash=intent.payload_hash,write_intent_hash=intent.write_intent_hash)
    business=BusinessPreconditionEvidence(evidence_id='preconditions',tenant_id='tenant-a',business_operation_id=request.business_operation_id,write_node_id=intent.node_id,
        tool_id=intent.tool_id,contract_hash=contract.contract_hash,payload_hash=intent.payload_hash,write_intent_hash=intent.write_intent_hash,
        mechanism=BusinessPreconditionMechanism.ETAG,evidence_ref='business-version:1',observed_at=NOW-timedelta(seconds=1),expires_at=NOW+timedelta(seconds=30),provider_atomic_enforcement=True)
    evidence=PreWriteEvidence(ValidationSummary.from_checks(tuple(context.checks)),approval_status=ApprovalStatus.APPROVED,approval_evidence_valid=True,
        runtime_preflight_passed=True,intent_binding_valid=True,idempotency_ready=True,durability_ready=True,trust_valid=True,replay_live_write_allowed=True)
    provider=ProviderIdempotencyEvidence(tool_id=contract.tool_id,contract_hash=contract.contract_hash,retention_policy='PROVIDER_DEFINED',provider_guarantee_ref='provider-guarantee',verified_at=NOW-timedelta(seconds=1),guaranteed_until=NOW+timedelta(days=8),durable_duplicate_guarantee=True)
    r=NslControlledWriteRequest(intent,context,contract,WriteContractEvidence(contract.tool_id,contract.contract_hash,contract.capability,contract.risk_level,True),evidence,business,proof,proof.approval_request_id,provider,'invocation-write-shadow',('trace:write-shadow',),NOW,NOW+timedelta(days=7),NOW)
    recorder.bind_request(r)
    validation=ApprovalEvidenceValidator().validate(proof,binding,recorder.approval_verifier(Verifier()),RecordedApprovalClock(NOW))
    if not validation.approval_gate_passed:return validation
    # This test models the original Primary resume handoff. It is not a live
    # approval claim, production authority, or protected WRITE acceptance.
    context.approvals.records[intent.approval_id]=ApprovalStatus.APPROVED
    recorder.controls=None  # The actual integration now captures its bound request.
    if capture is not None:capture.update(request=r,recorder=recorder,context=context)
    return await controlled_write_with_observation(recorder,public_api=public_api(),policy_port=ports,idempotency_port=ports,
        write_evidence_port=ports,write_port=ports,verification_port=ports).execute(r)
