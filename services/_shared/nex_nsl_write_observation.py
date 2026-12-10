"""Opt-in observation of the unchanged Primary; no authority or live adapters."""
from __future__ import annotations
from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from datetime import datetime, UTC
from enum import Enum
import hashlib

from nex_nsl_read_transport import canonical, strict_json, MAX_BYTES


class WriteShadowError(ValueError):
    def __init__(self, path):
        self.path = path
        super().__init__('WRITE shadow observation rejected at ' + path)


def digest(value):
    return 'sha256:' + hashlib.sha256(value).hexdigest()


def wire(value):
    """Detach actual admitted model fields without repr, pickle or user hooks."""
    from nsl.core import TypeRef, ValueEnvelope, encode_value
    from nsl.tools import ToolResultEnvelope
    if isinstance(value, ToolResultEnvelope):
        return dict(invocation_id=value.invocation_id,tool_id=value.tool_id,tool_version=value.tool_version,
            value=encode_value(value.value),type_info=value.type_info.to_data(),presence=value.presence.value,
            completeness=value.completeness.value,classification=value.classification.value,
            result_hash=value.result_hash,snapshot_ref=value.snapshot_ref)
    if isinstance(value, Enum): return value.value
    if isinstance(value, datetime):
        if value.tzinfo is None: raise WriteShadowError('$.observation.time')
        return value.astimezone(UTC).isoformat()
    if isinstance(value, TypeRef): return value.to_data()
    if isinstance(value, ValueEnvelope):
        return dict(value=encode_value(value.value), type=value.type_info.to_data(),
            presence=value.presence.value, completeness=value.completeness.value,
            classification=value.classification.value, provenance_refs=list(value.provenance_refs))
    if value is None or type(value) in (str, bool, int): return value
    if isinstance(value, Mapping): return {k:wire(v) for k,v in value.items()}
    if isinstance(value, (tuple,list)): return [wire(v) for v in value]
    if isinstance(value, (set,frozenset)): return [wire(v) for v in sorted(value)]
    if is_dataclass(value) and type(value).__module__.startswith('nsl.'):
        return {f.name:wire(getattr(value,f.name)) for f in fields(value)}
    raise WriteShadowError('$.observation.type')


def detached(value):
    from nsl.data_protection import ensure_no_credential_material
    data=wire(value); raw=canonical(data)
    # One bounded canonical wire contract also bounds retained observations.
    data=strict_json(raw); ensure_no_credential_material(data,'$.observation')
    return data


def request_view(request):
    from nsl.write_execution import WriteCallRequest
    if not isinstance(request,WriteCallRequest): raise WriteShadowError('$.write_request')
    return detached(request)


class PrimaryWriteRecorder:
    """Trusted host instrumentation, not an API accepting self-asserted receipts.

    Wrappers return the delegate's exact result or exception. An observer error
    is sticky but never raises into the Primary. No method calls a delegate
    twice, retries, reserves for Shadow, or publishes an approval.
    """
    def __init__(self):
        self.reads=[]; self.prefix=None; self.policy=None; self.reservation=None; self.write_request=None
        self.approval=None; self.approval_verified=None; self.controls=None
        self.failure_path=None; self.sealed=False; self.report=None
        self.decision=None; self.write_calls=0

    def fail(self,path):
        if self.failure_path is None: self.failure_path=path

    def observe(self,action):
        if self.sealed:
            self.fail('$.observation.sealed'); return
        before=(len(self.reads),self.prefix,self.policy,self.reservation,self.write_request,
            self.approval,self.approval_verified,self.controls,self.decision,self.write_calls)
        try:
            action()
            if len(canonical(self.snapshot()))>MAX_BYTES: raise WriteShadowError('$.observation.limit')
        except Exception:
            count,self.prefix,self.policy,self.reservation,self.write_request,self.approval,self.approval_verified,self.controls,self.decision,self.write_calls=before
            del self.reads[count:]
            # Fixed paths only: model keys, values and exception text are private.
            self.fail('$.observation.capture')

    def snapshot(self):
        return dict(reads=self.reads, prefix=self.prefix, policy=self.policy, reservation=self.reservation,
            write_request=self.write_request, approval=self.approval,
            approval_verified=self.approval_verified, controls=self.controls)

    def bind_request(self, request):
        def capture():
            from nsl.write_intent import WriteIntent
            from nsl.validation import PreWriteEvidence, BusinessPreconditionEvidence, WriteContractEvidence
            from nsl.idempotency import ProviderIdempotencyEvidence
            from nsl.runtime_models import ExecutionContext
            if (self.controls is not None or not isinstance(request.intent,WriteIntent)
                or not isinstance(request.context,ExecutionContext)
                or not isinstance(request.execution_evidence,PreWriteEvidence)
                or not isinstance(request.business_preconditions,BusinessPreconditionEvidence)
                or not isinstance(request.contract_evidence,WriteContractEvidence)
                or not isinstance(request.provider_idempotency_evidence,ProviderIdempotencyEvidence)):
                raise WriteShadowError('$.controls')
            self.controls=detached(dict(intent=request.intent, contract=request.contract_evidence,
                execution=request.execution_evidence, business=request.business_preconditions,
                provider=request.provider_idempotency_evidence, invocation_id=request.invocation_id,
                approval_request_id=request.approval_request_id, trace_refs=request.trace_refs,
                evaluated_at=request.evaluated_at, required_until=request.required_until,
                requested_at=request.requested_at, principal=request.context.request.principal,
                execution_id=request.context.identity.execution_id,
                business_operation_id=request.context.identity.business_operation_id,
                checks=request.context.checks))
        self.observe(capture)

    def on_stage(self, stage, value):
        def capture():
            if stage=='POLICY':
                if self.policy is not None: raise WriteShadowError('$.policy.duplicate')
                self.policy=detached(dict(request=value[0],decision=value[1]))
            elif stage=='DECISION': self.decision=detached(value)
            elif stage=='RESERVATION':
                data=detached(dict(proposed=value.evidence,result=value))
                if self.reservation is None: self.reservation=data
                elif self.reservation['result']!=data['result']: raise WriteShadowError('$.reservation.binding')
            elif stage=='WRITE_REQUEST': self.write_request=request_view(value)
            else: raise WriteShadowError('$.stage')
        if stage=='REQUEST': self.bind_request(value)
        else: self.observe(capture)

    def approval_verifier(self, delegate):
        owner=self
        class Verifier:
            def verify(self,evidence):
                result=delegate.verify(evidence)
                def capture():
                    from nsl.approval import ApprovalEvidence
                    if owner.approval is not None or not isinstance(evidence,ApprovalEvidence) or type(result) is not bool:
                        raise WriteShadowError('$.approval')
                    owner.approval=detached(evidence); owner.approval_verified=result
                owner.observe(capture)
                return result
        return Verifier()

    def idempotency_port(self,delegate):
        owner=self
        class Idempotency:
            async def reserve(self,evidence):
                result=await delegate.reserve(evidence)
                def capture():
                    from nsl.idempotency import IdempotencyReservation
                    if owner.reservation is not None or not isinstance(result,IdempotencyReservation): raise WriteShadowError('$.reservation')
                    owner.reservation=detached(dict(proposed=evidence,result=result))
                owner.observe(capture); return result
        return Idempotency()

    def write_port(self,delegate):
        owner=self
        class Write:
            async def execute(self,request):
                owner.write_calls+=1
                def capture():
                    view=request_view(request)
                    if owner.write_calls>1 or (owner.write_request is not None and owner.write_request!=view): raise WriteShadowError('$.write_request.duplicate')
                owner.observe(capture)
                return await delegate.execute(request)
        return Write()

    def runtime_engine(self,delegate):
        owner=self
        class Runtime:
            async def execute_controlled_prefix(self,*args,**kwargs):
                result=await delegate.execute_controlled_prefix(*args,**kwargs)
                def capture():
                    from nsl.runtime_models import ExecutionResult
                    r=result.result
                    if owner.prefix is not None or not isinstance(r,ExecutionResult): raise WriteShadowError('$.prefix')
                    owner.prefix=detached(dict(status=r.status,completeness=r.completeness,checks=r.checks,error=r.error))
                owner.observe(capture); return result
            async def prepare_controlled_write_intent(self,*args,**kwargs):
                return await delegate.prepare_controlled_write_intent(*args,**kwargs)
        return Runtime()

    def read_port(self,delegate,catalog):
        owner=self
        class Read:
            async def execute(self,request):
                try:
                    result=await delegate.execute(request)
                except BaseException as error:
                    def capture_error():
                        from nsl.tools import ToolExecutionError,ToolContractValidator
                        from nsl.data_protection import redact_text
                        contract=catalog.resolve(request.tool_id,request.tool_version)
                        if contract.capability!='READ' or not isinstance(error,ToolExecutionError): raise WriteShadowError('$.read.error')
                        ToolContractValidator().validate_request(request,contract)
                        if len(owner.reads)>=10_000: raise WriteShadowError('$.read.limit')
                        owner.reads.append(detached(dict(request=request,result=None,error=dict(code=error.code,message=redact_text(str(error))))))
                    owner.observe(capture_error)
                    raise
                def capture():
                    from nsl.tools import ToolContractValidator
                    contract=catalog.resolve(request.tool_id,request.tool_version)
                    if contract.capability!='READ': raise WriteShadowError('$.read.capability')
                    validator=ToolContractValidator(); validator.validate_request(request,contract)
                    validator.validate_result_structure(result,request); validator.validate_result(result,contract)
                    validator.validate_result_hash(result)
                    if len(owner.reads)>=10_000: raise WriteShadowError('$.read.limit')
                    owner.reads.append(detached(dict(request=request,result=result)))
                owner.observe(capture); return result
        return Read()
