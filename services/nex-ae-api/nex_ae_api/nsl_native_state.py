"""AE-owned durable native state; NSL validation is injected at the host boundary."""
from __future__ import annotations
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Callable, Any
from sqlalchemy import text

@dataclass(frozen=True)
class NativeStateError(Exception):
    path: str

    def __str__(self):
        return f'{self.path}: native controlled state rejected'

def canonical(value):
    try:
        raw = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()
    except (ValueError, TypeError, RecursionError):
        raise NativeStateError('$.state') from None
    if not 0 < len(raw) <= 8388608:
        raise NativeStateError('$.state.bytes')
    return raw

class NativeControlledStateStore:

    def __init__(self, session_factory, *, tenant_id: str, execution_id: str, business_operation_id: str, validate_checkpoint: Callable[[dict], None], validate_outcome: Callable[[dict], None], clock: Callable[[], datetime] | None=None):
        if not all((isinstance(v, str) and 0 < len(v) <= 128 for v in (tenant_id, execution_id, business_operation_id))):
            raise NativeStateError('$.identity')
        self.sessions = session_factory
        self.identity = dict(tenant_id=tenant_id, execution_id=execution_id, business_operation_id=business_operation_id)
        self.validate_checkpoint = validate_checkpoint
        self.validate_outcome = validate_outcome
        self.clock = clock or (lambda: datetime.now(UTC))

    def save_checkpoint(self, checkpoint):
        self.validate_checkpoint(checkpoint)
        if any((checkpoint.get(k) != self.identity[k] for k in ('execution_id', 'business_operation_id'))):
            raise NativeStateError('$.checkpoint.identity')
        version = checkpoint.get('checkpoint_version')
        if type(version) is not int or not 0 < version < 2 ** 63:
            raise NativeStateError('$.checkpoint.version')
        raw = canonical(checkpoint)
        proposed = self.identity | dict(version=version, body=raw, digest=hashlib.sha256(raw).hexdigest())
        with self.sessions() as s, s.begin():
            s.execute(text('INSERT INTO ae_native_nsl_checkpoint (tenant_id,execution_id,checkpoint_version,business_operation_id,body,body_sha256) VALUES (:tenant_id,:execution_id,:version,:business_operation_id,:body,:digest) ON CONFLICT DO NOTHING'), proposed)
            row = s.execute(text('SELECT body,body_sha256,business_operation_id FROM ae_native_nsl_checkpoint WHERE tenant_id=:tenant_id AND execution_id=:execution_id AND checkpoint_version=:version'), proposed).mappings().one()
            if bytes(row['body']) != raw or row['body_sha256'] != proposed['digest'] or row['business_operation_id'] != self.identity['business_operation_id']:
                raise NativeStateError('$.checkpoint.conflict')
        return None

    def checkpoint(self, version, *, claim_id=None):
        params = self.identity | dict(version=version, claim_id=claim_id)
        if type(version) is not int or not 0 < version < 2 ** 63:
            raise NativeStateError('$.checkpoint.version')
        with self.sessions() as s, s.begin():
            if claim_id is None:
                row = s.execute(text('SELECT body,body_sha256,business_operation_id FROM ae_native_nsl_checkpoint WHERE tenant_id=:tenant_id AND execution_id=:execution_id AND checkpoint_version=:version'), params).mappings().first()
            else:
                if not isinstance(claim_id, str) or not 0 < len(claim_id) <= 256:
                    raise NativeStateError('$.claim.id')
                row = s.execute(text('UPDATE ae_native_nsl_checkpoint SET claim_id=:claim_id WHERE tenant_id=:tenant_id AND execution_id=:execution_id AND checkpoint_version=:version AND business_operation_id=:business_operation_id AND claim_id IS NULL AND consumed=FALSE RETURNING body,body_sha256,business_operation_id'), params).mappings().first()
            if row is None:
                raise NativeStateError('$.claim')
            raw = bytes(row['body'])
            if hashlib.sha256(raw).hexdigest() != row['body_sha256'] or row['business_operation_id'] != self.identity['business_operation_id']:
                raise NativeStateError('$.checkpoint.integrity')
            data = json.loads(raw)
            self.validate_checkpoint(data)
            if data.get('execution_id') != self.identity['execution_id'] or data.get('business_operation_id') != self.identity['business_operation_id'] or data.get('checkpoint_version') != version:
                raise NativeStateError('$.checkpoint.identity')
        return data

    def latest_checkpoint(self):
        with self.sessions() as s:
            version = s.execute(text('SELECT max(checkpoint_version) FROM ae_native_nsl_checkpoint WHERE tenant_id=:tenant_id AND execution_id=:execution_id AND business_operation_id=:business_operation_id'), self.identity).scalar_one()
        if version is None:
            raise NativeStateError('$.checkpoint.missing')
        return self.checkpoint(version)

    def finish_claim(self, version, claim_id, *, consume):
        if type(version) is not int or not 0 < version < 2 ** 63 or (not isinstance(claim_id, str)) or (not claim_id):
            raise NativeStateError('$.claim')
        params = self.identity | dict(version=version, claim_id=claim_id, consumed=consume)
        with self.sessions() as s, s.begin():
            result = s.execute(text('UPDATE ae_native_nsl_checkpoint SET consumed=:consumed,claim_id=NULL WHERE tenant_id=:tenant_id AND execution_id=:execution_id AND checkpoint_version=:version AND business_operation_id=:business_operation_id AND claim_id=:claim_id AND consumed=FALSE'), params)
            if result.rowcount != 1:
                raise NativeStateError('$.claim.owner')
        return None

    def record_outcome(self, record, record_hash):
        self.validate_outcome(record)
        raw = canonical(record)
        identity = record['identity']
        if identity.get('tenant_id') != self.identity['tenant_id'] or identity.get('business_operation_id') != self.identity['business_operation_id']:
            raise NativeStateError('$.outcome.identity')
        flat = {k: v for k, v in record.items() if k != 'identity'} | identity
        actual = 'sha256:' + hashlib.sha256(b'NSL-WRITE-OUTCOME-V1\x00' + canonical(flat)).hexdigest()
        if actual != record_hash:
            raise NativeStateError('$.outcome.record_hash')
        now = self.clock()
        proposed = self.identity | dict(invocation_id=identity['invocation_id'], requested=record['requested_record_hash'], record_hash=record_hash, body=raw, digest=hashlib.sha256(raw).hexdigest(), persisted_at=now)
        with self.sessions() as s, s.begin():
            requested = s.execute(text('SELECT * FROM ae_nsl_write_evidence WHERE tenant_id=:tenant_id AND nsl_execution_id=:execution_id AND invocation_id=:invocation_id'), proposed).mappings().first()
            fields = {'tenant_id': 'tenant_id', 'business_operation_id': 'business_operation_id', 'invocation_id': 'invocation_id', 'node_id': 'write_node_id', 'tool_id': 'tool_id', 'idempotency_key': 'idempotency_key', 'payload_hash': 'payload_hash', 'approval_request_id': 'approval_request_id', 'write_intent_hash': 'write_intent_hash'}
            if requested is None or requested['record_hash'] != record['requested_record_hash'] or any((requested[v] != identity.get(k) for k, v in fields.items())):
                raise NativeStateError('$.outcome.requested_record')
            s.execute(text('INSERT INTO ae_native_nsl_outcome (tenant_id,execution_id,invocation_id,requested_record_hash,record_hash,body,body_sha256,persisted_at) VALUES (:tenant_id,:execution_id,:invocation_id,:requested,:record_hash,:body,:digest,:persisted_at) ON CONFLICT DO NOTHING'), proposed)
            saved = s.execute(text('SELECT body,body_sha256,record_hash,persisted_at FROM ae_native_nsl_outcome WHERE tenant_id=:tenant_id AND execution_id=:execution_id AND invocation_id=:invocation_id'), proposed).mappings().one()
            if bytes(saved['body']) != raw or saved['body_sha256'] != proposed['digest'] or saved['record_hash'] != record_hash:
                raise NativeStateError('$.outcome.conflict')
            persisted = saved['persisted_at']
        return dict(record_hash=record_hash, durable_ref='ae-postgresql:ae_native_nsl_outcome:' + record_hash, persisted_at=persisted.isoformat())
