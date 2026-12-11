"""Observational Python replay. No live tool, WRITE or fallback port is accepted."""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
import asyncio
from nsl.api import SkillExecutionJob
from nsl.audit import AuditEvent,InMemoryAuditSink,SnapshotRef
from nsl.core import DataClassification,Presence,Completeness,TypeRef,decode_value,ApprovalDecision,CommitState,VerificationStatus
from nsl.security import ExecutionPrincipal,PrincipalVerification
from nsl.ir import NsoCodec
from nsl.cli_config import load_tool_catalog_document
from nsl.runtime import RuntimeEngine
from nsl.replay import RecordedToolCall,ReplayToolExecutor
from nsl.tools import ToolResultEnvelope
from nsl.protected_snapshots import ProtectedSnapshotStore
from nsl.approval import ApprovalEvidence
from nsl.write_execution import WriteAttemptRecord,WriteOutcomeRecord,WriteOutcomeIdentity
from nsl.verification import VerificationResult
from nsl.write_replay import WriteReplayIdentity,WriteReplaySnapshotRecord,WriteReplayEvidenceKind,ProtectedWriteReplayBundle,WriteReplayEvidenceLoader
from nsl.write_replay_execution import ReplayWriteSession
from nex_nsl_read_transport import canonical
from nex_nsl_primary_host import NativePrimaryError
from nex_nsl_primary_validation import bounded
from nex_nsl_protected_write_ports import request as decode_request


def reference(v):
    return SnapshotRef(**(dict(v)|dict(classification=DataClassification(v['classification']))))


def principal(v):
    p=ExecutionPrincipal(**(dict(v)|dict(roles=frozenset(v['roles']),scopes=frozenset(v['scopes']),verification=PrincipalVerification(v['verification']))));p.validate(require_verified=True);return p


def domain(kind,body):
    v=deepcopy(body)
    if kind=='APPROVAL':
        for key in ('decided_at','expires_at'):v[key]=datetime.fromisoformat(v[key])if v[key]is not None else None
        return ApprovalEvidence(**(v|dict(decision=ApprovalDecision(v['decision']))))
    if kind=='WRITE_REQUEST':
        return WriteAttemptRecord(**(v|dict(requested_at=datetime.fromisoformat(v['requested_at']))))
    if kind=='COMMIT_OUTCOME':
        return WriteOutcomeRecord(**(v|dict(identity=WriteOutcomeIdentity(**v['identity']),commit_state=CommitState(v['commit_state']),recorded_at=datetime.fromisoformat(v['recorded_at']),evidence_refs=tuple(v['evidence_refs']))))
    if kind=='VERIFICATION_OUTCOME':
        return VerificationResult(**(v|dict(identity=WriteOutcomeIdentity(**v['identity']),commit_state=CommitState(v['commit_state']),status=VerificationStatus(v['status']),observed_at=datetime.fromisoformat(v['observed_at'])if v['observed_at']is not None else None)))
    raise NativePrimaryError('$.shadow.snapshot.kind')


class ReadOnlySnapshots(ProtectedSnapshotStore):
    """Real AE encrypted storage adapter for the frozen concrete Python interface.

    Core's loader requires this public base class. This implementation replaces
    its in-memory get with authenticated AE persistence and current OA checks.
    It exposes no put/delete or plaintext fallback to the observational runtime.
    """
    def __init__(self,backend):self.backend=backend
    def put(self,*_,**__):raise NativePrimaryError('$.shadow.storage_read_only')
    def delete(self,*_,**__):raise NativePrimaryError('$.shadow.storage_read_only')
    def purge_expired(self):raise NativePrimaryError('$.shadow.storage_read_only')
    def get(self,ref,p):
        p.validate(require_verified=True)
        if 'nsl:replay:read'not in p.scopes:
            raise NativePrimaryError('$.shadow.principal.scopes')
        b=self.backend.store.binding
        if p.tenant_id!=b['tenant_id']or p.subject_id!=b['subject_id']:
            raise NativePrimaryError('$.shadow.principal')
        # backend.get re-queries current authority, checks TTL, reference, AES-GCM
        # and independent integrity before disclosing any value.
        v=self.backend.get(dict(tenant_id=p.tenant_id,reference=dict(snapshot_id=ref.snapshot_id,tenant_id=ref.tenant_id,classification=ref.classification.value,value_hash=ref.value_hash,expires_at=ref.expires_at)))['value']
        if v['kind']=='NSL':
            d=decode_value(v['value'])
            return ToolResultEnvelope(**(d|dict(type_info=TypeRef.from_data(d['type_info']),presence=Presence(d['presence']),completeness=Completeness(d['completeness']),classification=DataClassification(d['classification']))))
        d=v['value']
        if isinstance(d,dict)and set(d)=={'kind','body'}:
            return domain(d['kind'],d['body'])
        return deepcopy(d)


class PythonReplayObserver:
    def __init__(self,*,snapshots,nso_bytes,catalog_document):
        self.snapshots=snapshots;self.storage=ReadOnlySnapshots(snapshots);self.skill=NsoCodec.decode(nso_bytes);self.catalog=load_tool_catalog_document(catalog_document)
    def __call__(self,frame,execution):
        # Refusal is retained separately by the Worker; it cannot change Primary.
        bounded(execution)
        return asyncio.run(self.compare(frame,execution))
    async def compare(self,frame,execution):
        current=principal(self.snapshots.current());p=self.snapshots.store.binding
        job=SkillExecutionJob.from_data(frame['job']);request=job.to_runtime_request()
        request=replace(request,business_operation_id=frame['business_operation_id'],principal=current)
        if (self.skill.skill_id,self.skill.skill_version,self.skill.semantic_hash)!=(p['skill_id'],p['skill_version'],p['semantic_hash']):
            raise NativePrimaryError('$.shadow.skill')
        events=execution['audit_events']
        for event in events:
            if AuditEvent.from_data(event).to_data()!=event:
                raise NativePrimaryError('$.shadow.audit')
        phase=execution['phase'];evidence=execution['evidence'];read_report=None;write_report=None
        if phase in ('READ','SUSPEND'):
            comparison=evidence['read_comparison']
            calls=tuple(RecordedToolCall(tool_id=v['tool_id'],tool_version=v['tool_version'],argument_hash=v['argument_hash'],result_ref=reference(v['result_ref']))for v in comparison['calls'])
            replay=ReplayToolExecutor(calls,self.storage);runtime=RuntimeEngine(self.catalog)
            if phase=='READ':
                result=await runtime.execute(self.skill,request,replay,InMemoryAuditSink())
            else:result=(await runtime.execute_controlled_prefix(self.skill,request,replay,InMemoryAuditSink())).result
            replay.assert_consumed();result_hash='sha256:'+sha256(canonical(result.to_data())).hexdigest()
            if result_hash!=comparison['runtime_result_hash']:
                raise NativePrimaryError('$.shadow.read.result')
            read_report=dict(status='MATCH',runtime_result_hash=result_hash,recorded_read_calls=replay.call_count,live_read_calls=0,live_write_calls=0)
        if phase=='RESUME':
            c=evidence['write_comparison'];data=c['bundle'];identity=WriteReplayIdentity(**data['source_identity'])
            records=tuple(WriteReplaySnapshotRecord(sequence=r['sequence'],kind=WriteReplayEvidenceKind(r['kind']),identity=WriteReplayIdentity(**r['identity']),snapshot_ref=reference(r['snapshot_ref']),record_hash=r['record_hash'])for r in data['records'])
            bundle=ProtectedWriteReplayBundle(schema_version=data['schema_version'],source_identity=identity,records=records,manifest_hash=data['manifest_hash'])
            session=ReplayWriteSession.open(bundle,WriteReplayEvidenceLoader(self.storage),current)
            call_data=self.storage.get(reference(c['call_ref']),current);call=decode_request(call_data)
            observed=await session.execute_write(call);session.assert_complete()
            outcome=observed.outcome
            if outcome!=domain('COMMIT_OUTCOME',evidence['outcome'])or observed.side_effect_performed or observed.automatic_retry_allowed:
                raise NativePrimaryError('$.shadow.write.outcome')
            write_report=dict(status='MATCH',manifest_hash=bundle.manifest_hash,recorded_write_calls=session.write_call_count,live_write_calls=0,automatic_write_retries=0)
        return dict(status='MATCH',phase=phase,audit_events=len(events),read=read_report,write=write_report,live_read_calls=0,live_write_calls=0)
