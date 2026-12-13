"""Bounded deterministic observational evidence, with no execution/storage ports."""
from dataclasses import dataclass
from decimal import Decimal, Context, localcontext, ROUND_HALF_EVEN
import hashlib
import json
import re

from nsl.data_protection import ensure_no_credential_material

ORACLE = '28a949ec96581cbdc52c8133527b23bb5b72ee0a'
CORE = '8352c9eefd89d28ca242198fc2d14316a342b5fd'
PARITY = '0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074'
PARENT = '7db6ffe8fdb833df5035c09d46bbf178d92dcdaad141407be6eb1f05b52c2896'
PRODUCER = '8e4906e2b0e485a1ee90e65b42a4bcfd3ed6caab'
WHEEL = 'a89ce5fde1a32749565ba0906a2f1faf1d440ff6db2dfc07c0b2a581378507cb'
KINDS = frozenset(('compile', 'read_replay', 'write_replay', 'offline'))


@dataclass(frozen=True)
class WatchError(Exception):
    path: str
    diagnostic_code = None

    def __str__(self):
        return f'{self.path}: compatibility watch rejected'


def fail(path):
    raise WatchError(path)


@dataclass(frozen=True)
class WatchLimits:
    max_records: int
    max_bytes: int
    max_depth: int
    max_nodes: int

    def __post_init__(self):
        for value, maximum in ((self.max_records, 1024), (self.max_bytes, 8_388_608), (self.max_depth, 128), (self.max_nodes, 100_000)):
            if type(value) is not int or not 1 <= value <= maximum:
                fail('$.watch.limits')


def canonical(value, limits):
    pending = [(value, 1)]
    nodes = 0
    while pending:
        item, depth = pending.pop()
        nodes += 1
        if nodes > limits.max_nodes or depth > limits.max_depth:
            fail('$.watch.structure')
        if type(item) is dict:
            if any(type(k) is not str for k in item):
                fail('$.watch.mapping')
            if nodes + len(pending) + len(item) > limits.max_nodes:
                fail('$.watch.structure')
            pending.extend((v, depth + 1) for v in item.values())
        elif type(item) is list:
            if nodes + len(pending) + len(item) > limits.max_nodes:
                fail('$.watch.structure')
            pending.extend((v, depth + 1) for v in item)
        elif item is not None and type(item) not in (str, int, bool):
            fail('$.watch.value')
    try:
        ensure_no_credential_material(value, 'compatibility_watch')
        raw = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()
    except (ValueError, TypeError, RecursionError, UnicodeError):
        fail('$.watch.wire')
    if len(raw) > limits.max_bytes:
        fail('$.watch.bytes')
    return raw


def digest(raw):
    return 'sha256:' + hashlib.sha256(raw).hexdigest()


def hash_ref(value):
    if type(value) is not str or re.fullmatch(r'sha256:[0-9a-f]{64}', value) is None:
        fail('$.watch.hash')
    return value


class CompatibilityWatch:
    """Explicit expected cases prevent an empty/partial run becoming a pass.

    Records are immutable canonical bytes. Exact duplicates do not increase the
    denominator. A conflicting/invalid addition latches an error until a new
    watch is created; prior evidence remains intact. This object routes nothing.
    """
    def __init__(self, *, environment, expected_cases, limits):
        if environment not in ('local_mock', 'test') or not isinstance(limits, WatchLimits):
            fail('$.watch.environment')
        if type(expected_cases) is not dict or not 1 <= len(expected_cases) <= limits.max_records:
            fail('$.watch.expected')
        for name, kind in expected_cases.items():
            if type(name) is not str or re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}', name) is None or type(kind) is not str or kind not in KINDS:
                fail('$.watch.case')
        canonical(expected_cases, limits)
        self.environment, self.limits = environment, limits
        self._expected = dict(expected_cases)
        self._records = {}
        self._fault = None

    def compare(self, case_id, primary, reference):
        try:
            a, b = canonical(primary, self.limits), canonical(reference, self.limits)
            return self.record(case_id, status='MATCH' if a == b else 'MISMATCH', primary_hash=digest(a), reference_hash=digest(b), path=None if a == b else '$.watch.comparison')
        except WatchError as exc:
            self._fault = self._fault or exc.path
            raise

    def record(self, case_id, *, status, primary_hash, reference_hash, path):
        try:
            if self._fault is not None:
                fail('$.watch.latched')
            if case_id not in self._expected or status not in ('MATCH', 'MISMATCH', 'ERROR'):
                fail('$.watch.record')
            hash_ref(primary_hash)
            if reference_hash is not None:
                hash_ref(reference_hash)
            if (status == 'MATCH' and (reference_hash is None or path is not None)) or (status != 'MATCH' and path not in ('$.watch.comparison', '$.watch.replay', '$.watch.compile')):
                fail('$.watch.record')
            value = dict(case_id=case_id, kind=self._expected[case_id], status=status, primary_hash=primary_hash, reference_hash=reference_hash, path=path, diagnostic_code=None, live_read_calls=0, live_write_calls=0, automatic_write_retries=0)
            raw = canonical(value, self.limits)
            prior = self._records.get(case_id)
            if prior is not None:
                if raw != prior:
                    fail('$.watch.conflict')
                return False
            prospective = dict(self._records, **{case_id: raw})
            canonical(self._report(prospective), self.limits)
            self._records[case_id] = raw
            return True
        except (WatchError, TypeError) as exc:
            self._fault = self._fault or (exc.path if isinstance(exc, WatchError) else '$.watch.record')
            raise WatchError(self._fault) from None

    def _report(self, records):
        rows = [json.loads(records[k]) for k in sorted(records)]
        missing = sorted(set(self._expected) - set(records))
        counts = {s: sum(v['status'] == s for v in rows) for s in ('MATCH', 'MISMATCH', 'ERROR')}
        comparable = counts['MATCH'] + counts['MISMATCH']
        with localcontext(Context(prec=28, rounding=ROUND_HALF_EVEN)) as context:
            context.prec = 28
            context.rounding = ROUND_HALF_EVEN
            rate = None if comparable == 0 else f"{Decimal(100) * counts['MISMATCH'] / comparable:.2f}"
        status = 'ERROR' if self._fault or counts['ERROR'] else 'MISMATCH' if counts['MISMATCH'] else 'INCOMPLETE' if missing else 'ISOLATED_MATCH'
        return dict(format='NEX-NSL-COMPATIBILITY-WATCH', schema_version='1.0', environment=self.environment, scope='DEV_TEST_ISOLATED_ONLY', status=status, production_acceptance='DEFERRED', r15_s02='INCOMPLETE', oracle_commit=ORACLE, core_commit=CORE, parity_lock_sha256=PARITY, reference_wheel_sha256=WHEEL, parent_admission_sha256=PARENT, expected_cases=self._expected, missing_cases=missing, counts=counts, externally_relevant_mismatch=dict(numerator=counts['MISMATCH'], denominator=comparable, percent=rate), fault_path=self._fault, diagnostic_code=None, records=rows, live_read_calls=0, live_write_calls=0, automatic_write_retries=0)

    def report(self):
        raw = canonical(self._report(self._records), self.limits)
        return json.loads(raw)

    def to_bytes(self):
        return canonical(self.report(), self.limits)
