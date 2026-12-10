"""Platform-owned typed port bridge for the protected native test executable."""
from __future__ import annotations
import asyncio
import json
import threading
from types import MappingProxyType
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4
from nsl.core import ValueEnvelope, TypeRef, Presence, Completeness, DataClassification, RiskLevel, CommitState, decode_value
from nsl.data_protection import ensure_no_credential_material as _screen
from nsl.checkpoints import ExecutionCheckpoint
from nsl.approval import ApprovalEvidence, ApprovalRequest
from nsl.idempotency import IdempotencyEvidenceRecord
from nsl.validation import BusinessPreconditionEvidence, BusinessPreconditionMechanism, WritePolicyRequest
from nsl.write_execution import WriteCallRequest, WriteAttemptRecord, WriteOutcomeIdentity, WriteOutcomeRecord
from nex_nsl_read_transport import canonical
from nex_nsl_write_observation import wire
from nex_nsl_protected_write_host import ProtectedWriteHostError, digest

def ensure_no_credential_material(value):
    _screen(value, 'protected_write')

def instant(value):
    d = datetime.fromisoformat(value)
    if d.tzinfo is None:
        raise ProtectedWriteHostError('$.time')
    return d.astimezone(UTC)

def envelope(v):
    ensure_no_credential_material(v)
    if set(v) != {'value', 'type', 'presence', 'completeness', 'classification', 'provenance_refs'}:
        raise ProtectedWriteHostError('$.envelope')
    return ValueEnvelope(decode_value(v['value']), TypeRef.from_data(v['type']), Presence(v['presence']), Completeness(v['completeness']), DataClassification(v['classification']), tuple(v['provenance_refs']))

def business(v):
    v = dict(v)
    v['observed_at'] = instant(v['observed_at'])
    v['expires_at'] = instant(v['expires_at'])
    v['mechanism'] = BusinessPreconditionMechanism(v['mechanism'])
    return BusinessPreconditionEvidence(**v)

def request(v):
    v = dict(v)
    v['arguments'] = {k: envelope(x) for k, x in v['arguments'].items()}
    v['business_preconditions'] = business(v['business_preconditions'])
    v['trace_refs'] = tuple(v['trace_refs'])
    return WriteCallRequest(**v)

def approval(v):
    v = dict(v)
    v['expires_at'] = instant(v['expires_at']) if v['expires_at'] else None
    v['risk_level'] = RiskLevel(v['risk_level'])
    v['data_classification'] = DataClassification(v['data_classification'])
    return ApprovalRequest(**v)

def validate_checkpoint(v):
    ensure_no_credential_material(v)
    ExecutionCheckpoint.from_bytes(canonical(v))

def validate_outcome(v):
    ensure_no_credential_material(v)
    v = dict(v)
    v['identity'] = WriteOutcomeIdentity(**v['identity'])
    v['recorded_at'] = instant(v['recorded_at'])
    v['commit_state'] = CommitState(v['commit_state'])
    v['evidence_refs'] = tuple(v['evidence_refs'])
    WriteOutcomeRecord(**v)

class NativeProtectedPorts:
    """Dependencies are bound by the protected host, never by an NSL input flag."""

    def __init__(self, *, state, protected_requests, wc_repository, wc_service, policy, idempotency, requested, provider, verification, current_authorization, assert_environment, control_source, artifact_bindings, tenant_id, execution_id, business_operation_id, subject_id, approver_id, skill, catalog):
        self.state = state
        self.protected_requests = protected_requests
        self.wc_repository = wc_repository
        self.wc_service = wc_service
        self.policy = policy
        self.idempotency = idempotency
        self.requested = requested
        self.provider = provider
        self.verification = verification
        self.current_authorization = current_authorization
        self.assert_environment = assert_environment
        self.control_source = control_source
        self.artifact_bindings = MappingProxyType(dict(artifact_bindings))
        self.tenant_id = tenant_id
        self.execution_id = execution_id
        self.business_operation_id = business_operation_id
        self.subject_id = subject_id
        self.approver_id = approver_id
        self.skill = skill
        self.catalog = catalog
        self.intent = None
        self.version = None
        self.approval_request_id = 'native-approval-' + uuid4().hex
        self.invocation_id = 'native-write-' + uuid4().hex
        self.calls = []
        self.dispatched = False
        self.provider_errors = []
        self._dispatch_lock = threading.Lock()

    def _bound(self, v):
        for key, expected in [('tenant_id', self.tenant_id), ('execution_id', self.execution_id), ('business_operation_id', self.business_operation_id)]:
            if key in v and v[key] != expected:
                raise ProtectedWriteHostError('$.port.identity')

    def _authority(self, subject=None):
        auth = self.current_authorization.effective_authorization(tenant_id=self.tenant_id, subject_id=subject or self.subject_id)
        if auth.get('active') is not True or auth.get('tenant_id') != self.tenant_id or auth.get('subject_id') != (subject or self.subject_id):
            raise ProtectedWriteHostError('$.principal')
        return auth

    def dispatch(self, method, v, cancel):
        ensure_no_credential_material(v)
        if isinstance(v, dict):
            self._bound(v)
        self.calls.append(method)
        if method == 'admit':
            self.assert_environment()
            auth = self._authority()
            if set(v) != {'execution_id', 'business_operation_id', 'principal', 'request_timestamp'}:
                raise ProtectedWriteHostError('$.request.principal')
            stamp = instant(v['request_timestamp'])
            elapsed = (datetime.now(UTC) - stamp).total_seconds()
            if not 0 <= elapsed <= 30:
                raise ProtectedWriteHostError('$.request.time')
            principal = v['principal']
            expected = dict(tenant_id=self.tenant_id, subject_id=self.subject_id, actor_type='USER', verification='VERIFIED', auth_context_ref='oa-revision:' + auth['revision_hash'])
            if any((principal.get(k) != value for k, value in expected.items())) or sorted(principal.get('roles', ())) != sorted(auth['roles']) or sorted(principal.get('scopes', ())) != sorted(auth['scopes']):
                raise ProtectedWriteHostError('$.request.principal')
            return None
        if method == 'artifact.admit':
            if v != self.artifact_bindings:
                raise ProtectedWriteHostError('$.artifact.admission')
            return None
        if method == 'prepare':
            self._bound(v['intent'])
            auth = self._authority()
            contract = self.catalog.resolve(v['intent']['tool_id'], '1.0.0')
            if contract.required_scope not in auth['scopes'] or 'nsl:skill:execute' not in auth['scopes']:
                raise ProtectedWriteHostError('$.prepare.scope')
            self.intent = v['intent']
            return dict(approval_request_id=self.approval_request_id, expires_at=(datetime.now(UTC) + timedelta(minutes=10)).isoformat())
        if method == 'checkpoint.save':
            self.state.save_checkpoint(v)
            self.version = v['checkpoint_version']
            return None
        if method == 'checkpoint.claim':
            return self.state.checkpoint(v['version'], claim_id=v['claim_id'])
        if method in ('checkpoint.release', 'checkpoint.consume'):
            return self.state.finish_claim(v['version'], v['claim_id'], consume=method == 'checkpoint.consume')
        if method == 'approval.publish':
            return self._publish(v)
        if method == 'approval.verify':
            expected = self._proof()
            if set(expected) != set(v):
                return False
            for key in ('decided_at', 'expires_at'):
                if expected[key] is not None:
                    expected[key] = instant(expected[key])
                v = dict(v)
                v[key] = instant(v[key]) if v[key] is not None else None
            return expected == v and 'approval:decide' in self._authority(self.approver_id).get('scopes', ())
        if method == 'resume':
            return self._resume()
        if method == 'policy':
            auth = self._authority()
            q = dict(v)
            q['risk_level'] = RiskLevel(q['risk_level'])
            policy_request = WritePolicyRequest(**q)
            contract = self.catalog.resolve(q['tool_id'], '1.0.0')
            return self.policy_snapshot.consume(request=policy_request, current_revision=auth['revision_hash'], current_contract_hash=contract.contract_hash, authorize=self.policy.authorize_write)
        if method == 'idempotency.reserve':
            q = dict(v)
            q['retained_until'] = instant(q['retained_until'])
            return wire(asyncio.run(self.idempotency.reserve(IdempotencyEvidenceRecord(**q))))
        if method == 'write.requested':
            q = dict(v)
            q['requested_at'] = instant(q['requested_at'])
            return wire(asyncio.run(self.requested.record_requested(WriteAttemptRecord(**q))))
        if method == 'write.outcome':
            return self.state.record_outcome(v['record'], v['record_hash'])
        if method == 'write.execute':
            q = request(v)
            auth = self._authority()
            c = self.catalog.resolve(q.tool_id, '1.0.0')
            if c.capability.value != 'WRITE' or c.contract_hash != q.contract_hash or c.required_scope not in auth['scopes'] or ('nsl:skill:execute' not in auth['scopes']):
                raise ProtectedWriteHostError('$.provider.contract')
            protected = self.protected_requests.load_request(tenant_id=self.tenant_id, approval_request_id=q.approval_request_id)
            for key, actual in [('execution_id', q.execution_id), ('business_operation_id', q.business_operation_id), ('tool_id', q.tool_id), ('write_node_id', q.node_id), ('approval_id', q.approval_id), ('payload_hash', q.payload_hash), ('write_intent_hash', q.write_intent_hash)]:
                if protected[key] != actual:
                    raise ProtectedWriteHostError('$.provider.binding')
            from nsl.write_intent import compute_payload_hash, compute_write_intent_hash
            if compute_payload_hash(q.arguments) != q.payload_hash or compute_write_intent_hash(skill_semantic_hash=protected['skill_semantic_hash'], write_node_id=q.node_id, tool_id=q.tool_id, payload_hash=q.payload_hash) != q.write_intent_hash:
                raise ProtectedWriteHostError('$.provider.payload')
            self.policy_snapshot.require_current()
            with self._dispatch_lock:
                if self.dispatched or not self.policy_snapshot.authorized:
                    raise ProtectedWriteHostError('$.provider.consumed')
                self.dispatched = True
            result = asyncio.run(self._execute_provider(q, cancel))
            from nsl.write_execution import WriteCommitted
            data = wire(result.result if isinstance(result, WriteCommitted) else result)
            data['commit_state'] = result.commit_state.value
            return data
        if method == 'verify':
            self._bound(v['identity'])
            auth = self._authority()
            contract = self.catalog.resolve(v['verification_tool_id'], '1.0.0')
            if contract.capability.value != 'READ' or contract.required_scope not in auth['scopes']:
                raise ProtectedWriteHostError('$.verification.scope')
            return self.verification(v)
        if method == 'read':
            raise ProtectedWriteHostError('$.read.unregistered')
        raise ProtectedWriteHostError('$.method')

    def _publish(self, v):
        self._bound(v)
        q = approval(v)
        cp = self.state.checkpoint(self.version)
        if cp['execution_id'] != v['execution_id'] or cp['business_operation_id'] != v['business_operation_id']:
            raise ProtectedWriteHostError('$.approval.checkpoint')
        self.approval_request_id = v['approval_request_id']
        protected = self.protected_requests.persist(q)
        work = dict(schema_version='wc_approval_work_item.v1', tenant_id=self.tenant_id, approval_work_item_id=str(uuid4()), approval_domain='NSL_WRITE', source_ref=q.approval_request_id, semantic_hash=protected['approval_request_hash'], title='Approve protected native WRITE', display_safe_summary='{}', approval_provider_type='NSL', approval_target_ref=q.approval_request_id, target_approver_ref=self.approver_id, target_role_ref=None, target_org_scope_ref=None, target_project_scope_ref=None, agent_execution_id=str(uuid4()), executable_step_id='native-step', nsl_execution_id=self.execution_id, business_operation_id=self.business_operation_id, approval_request_id=q.approval_request_id, protected_request_ref=protected['protected_request_ref'], resume_target_ref=f'ae-native-checkpoint:{self.execution_id}:{self.version}', state='PENDING', created_at=datetime.now(UTC).isoformat(), expires_at=q.expires_at.isoformat(), version=1)
        self.wc_service.create_or_get(work)
        return None

    def _proof(self):
        q = self.protected_requests.load_request(tenant_id=self.tenant_id, approval_request_id=self.approval_request_id)
        item = self.wc_repository.get_by_source(tenant_id=self.tenant_id, approval_domain='NSL_WRITE', source_ref=self.approval_request_id)
        if item is None or item['state'] != 'APPROVED' or item['business_operation_id'] != self.business_operation_id or (item['nsl_execution_id'] != self.execution_id):
            raise ProtectedWriteHostError('$.approval.decision')
        decision = self.wc_repository.get_decision(tenant_id=self.tenant_id, approval_work_item_id=item['approval_work_item_id'])
        if decision is None or decision['decided_by'] != self.approver_id:
            raise ProtectedWriteHostError('$.approval.issuer')
        proof = {k: q[k] for k in ('tenant_id', 'execution_id', 'business_operation_id', 'approval_id', 'approval_request_id', 'skill_semantic_hash', 'payload_hash', 'write_intent_hash')}
        proof.update(decision='APPROVED', approver_id=self.approver_id, decided_at=decision['decided_at'], expires_at=q['expires_at'], evidence_integrity=digest(canonical(dict(request=q, work_item=item, decision=decision))))
        return proof

    def _resume(self):
        if self.version is None:
            checkpoint = ExecutionCheckpoint.from_bytes(canonical(self.state.latest_checkpoint()))
            metadata = json.loads(checkpoint.state_payload)['checkpoint']
            requests = metadata['approval_request_ids_by_write_node']
            if len(requests) != 1:
                raise ProtectedWriteHostError('$.checkpoint.approval_request_ids')
            self.version = checkpoint.checkpoint_version
            self.approval_request_id = next(iter(requests.values()))
        proof = self._proof()
        self._authority()
        now = datetime.now(UTC)
        q = self.protected_requests.load_request(tenant_id=self.tenant_id, approval_request_id=self.approval_request_id)
        contract = self.catalog.resolve(q['tool_id'], '1.0.0')
        controls = self.control_source(request=q, contract=contract, now=now, invocation_id=self.invocation_id)
        ensure_no_credential_material(controls)
        from nex_nsl_policy_snapshot import SingleUsePolicySnapshot
        policy_request = WritePolicyRequest(tenant_id=self.tenant_id, subject_id=self.subject_id, action='WRITE', tool_id=q['tool_id'], risk_level=contract.risk_level, business_operation_id=self.business_operation_id, write_node_id=q['write_node_id'], write_intent_hash=q['write_intent_hash'])
        authority = self._authority()
        decision = self.policy.authorize_write(policy_request)
        self.policy_snapshot = SingleUsePolicySnapshot(request=policy_request, decision=decision, revision=authority['revision_hash'], contract_hash=contract.contract_hash, additional_expiries=[q['expires_at'], controls['business']['expires_at']])
        controls = dict(controls, guard_evaluated_at=self.policy_snapshot.guard_time.isoformat())
        return dict(approval=proof, checkpoint_version=self.version, approval_id=q['approval_id'], write_node_id=q['write_node_id'], write_intent_hash=q['write_intent_hash'], payload_hash=q['payload_hash'], claim_id='native-claim-' + uuid4().hex, controls=controls)

    async def _execute_provider(self, request, cancel):
        task = asyncio.create_task(self.provider.execute(request))
        while not task.done() and (not cancel.is_set()):
            await asyncio.wait({task}, timeout=0.005)
        if not task.done():
            task.cancel()
        try:
            return await task
        except asyncio.CancelledError:
            self.provider_errors.append('CANCELLED')
            raise ProtectedWriteHostError('$.provider.cancelled') from None
        except (TimeoutError, ConnectionError) as exc:
            kind = 'timeout' if isinstance(exc, TimeoutError) else 'connection_lost'
            self.provider_errors.append(kind.upper())
            raise ProtectedWriteHostError('$.provider.' + kind) from None
        except Exception as exc:
            self.provider_errors.append(type(exc).__name__)
            raise ProtectedWriteHostError('$.provider.exception') from None
