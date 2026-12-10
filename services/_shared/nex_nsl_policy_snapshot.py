"""One-use current-policy attestation for frozen Runtime's explicit guard clock."""
from datetime import UTC, datetime
from types import MappingProxyType
import threading
from nex_nsl_protected_write_host import ProtectedWriteHostError
from nex_nsl_write_observation import wire
from nex_nsl_protected_write_ports import instant

class SingleUsePolicySnapshot:

    def __init__(self, *, request, decision, revision, contract_hash, additional_expiries=(), now=None):
        self.request = MappingProxyType(wire(request))
        self.decision = MappingProxyType(wire(decision))
        self.revision = revision
        self.contract_hash = contract_hash
        self.used = False
        self.authorized = False
        self.expiries = tuple((instant(x) for x in additional_expiries if x is not None))
        self._lock = threading.Lock()
        self.guard_time = now or datetime.now(UTC)
        if not instant(self.decision['evaluated_at']) <= self.guard_time < instant(self.decision['expires_at']):
            raise ProtectedWriteHostError('$.policy.snapshot.time')

    def consume(self, *, request, current_revision, current_contract_hash, authorize, now=None):
        with self._lock:
            if self.used:
                raise ProtectedWriteHostError('$.policy.snapshot.consumed')
            self.used = True
        if wire(request) != self.request or current_revision != self.revision or current_contract_hash != self.contract_hash:
            raise ProtectedWriteHostError('$.policy.snapshot.binding')
        current = wire(authorize(request))
        clock = now or datetime.now(UTC)
        original = self.decision
        fields = set(original) - {'evaluated_at', 'expires_at'}
        if set(current) != set(original) or any((current[k] != original[k] for k in fields)):
            raise ProtectedWriteHostError('$.policy.snapshot.changed')
        if not instant(current['evaluated_at']) <= clock < instant(current['expires_at']) or clock >= instant(original['expires_at']):
            raise ProtectedWriteHostError('$.policy.snapshot.expired')
        self.require_current(clock)
        self.authorized = True
        return dict(original)

    def require_current(self, now=None):
        now = now or datetime.now(UTC)
        if any((now >= expiry for expiry in [instant(self.decision['expires_at']), *self.expiries])):
            raise ProtectedWriteHostError('$.policy.snapshot.expired')
