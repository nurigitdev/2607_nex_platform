"""Preparatory rollout contract tests; no production host or grant is implied."""
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
import sys
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text as sql
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services/nsl-production"))
from nex_nsl_production import model
from nex_nsl_production.ledger import RolloutLedger, StorageBoundary
from nex_nsl_production.model import LimitedPrimaryError, RolloutDescriptor, digest

NOW = datetime(2026, 12, 11, 1, tzinfo=UTC)


def descriptor(**changes):
    value = dict(schema_version="nex.nsl.limited-rollout/1.0", rollout_id=str(uuid4()), tenant_id="test-tenant", skill_id="TEST.READ", skill_version="1.0.0", semantic_hash="sha256:" + "1" * 64, package_hash="sha256:" + "2" * 64, contracts={"TEST.GET": "sha256:" + "3" * 64}, operations=["READ"], admission_sha256="4" * 64, producer_commit="5" * 40, activated_from=(NOW - timedelta(seconds=1)).isoformat(), expires_at=(NOW + timedelta(minutes=30)).isoformat(), max_new_jobs=10, max_inflight=1, python_wheel_sha256=model.PYTHON_WHEEL)
    return dict(value, **changes)


def request(d, **changes):
    value = {k: deepcopy(d[k]) for k in ("tenant_id", "skill_id", "skill_version", "semantic_hash", "package_hash", "contracts")}
    value.update(subject_id="test-subject", business_operation_id=str(uuid4()), execution_id=str(uuid4()), operation="READ", input_hash="sha256:" + "6" * 64)
    return dict(value, **changes)


def artifact(d):
    return dict(admission_sha256=d["admission_sha256"], producer_commit=d["producer_commit"], core_commit=model.CORE, parity_lock_sha256=model.PARITY, python_wheel_sha256=model.PYTHON_WHEEL)


class Harness:
    def __init__(self, engine):
        self.engine = engine
        self.sessions = sessionmaker(engine)
        self.d = descriptor()
        self.revoked = False
        self.operator_revoked = False
        self.now = NOW
        self.key = b"r" * 32
        self.verify = artifact
        self.operator_calls = []
        self.auth_calls = []
        self.ledger = self.reopen()

    def authorize(self, r):
        self.auth_calls.append(deepcopy(r))
        if self.revoked:
            raise LimitedPrimaryError("$.current_authority")

    def operator(self, action, rollout):
        self.operator_calls.append((action, rollout))
        if self.operator_revoked:
            raise LimitedPrimaryError("$.operator_authority")
        return "test-authority-reference"

    def reopen(self, **changes):
        return RolloutLedger(self.sessions, **dict(dict(realm="rehearsal", key=self.key, authorize_operator=self.operator, authorize_request=self.authorize, verify_artifact=lambda d: self.verify(d), clock=lambda: self.now), **changes))

    def publish(self):
        return self.ledger.publish(self.d)

    def activate(self):
        self.publish()
        return self.ledger.set_state(self.d["rollout_id"], expected_revision=1, active=True)

    def assign(self, r=None):
        return self.ledger.assign(self.d["rollout_id"], r or request(self.d))

    def transition(self, r, owner, state):
        return self.ledger.transition(self.d["rollout_id"], r, owner["owner_hash"], expected_version=owner["version"], state=state, evidence_ref="protected-result-reference")

    def count(self, table):
        with self.engine.connect() as c:
            return c.execute(sql("SELECT count(*) FROM " + table)).scalar_one()


@pytest.fixture
def h(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "rollout.sqlite"))
    raw = (ROOT / "database/nex-ae-api/limited-primary-migrations/0001_rollout.sql").read_text()
    with engine.begin() as c:
        for statement in raw.split(";"):
            if statement.strip():
                c.exec_driver_sql(statement)
    result = Harness(engine)
    yield result
    engine.dispose()


@pytest.mark.parametrize("key,value", [
    ("schema_version", "unknown"), ("rollout_id", "bad"), ("rollout_id", None),
    ("tenant_id", "*"), ("skill_id", ""), ("skill_version", "x" * 257),
    ("semantic_hash", "SHA256:" + "1" * 64), ("package_hash", "sha256:" + "A" * 64),
    ("admission_sha256", 4 * 10**63), ("producer_commit", 5 * 10**39),
    ("python_wheel_sha256", "0" * 64), ("operations", []), ("operations", ["READ", "READ"]),
    ("operations", ["DELETE"]), ("operations", [None]), ("operations", "READ"),
    ("operations", ["READ"] * 5), ("contracts", []), ("contracts", {}),
    ("contracts", {"*": "sha256:" + "1" * 64}), ("contracts", {"A": "bad"}),
    ("max_new_jobs", 0), ("max_new_jobs", 100001), ("max_new_jobs", True),
    ("max_inflight", 0), ("max_inflight", 1025), ("max_inflight", True),
    ("max_inflight", 11), ("expires_at", NOW.replace(tzinfo=None).isoformat()),
    ("expires_at", "bad"), ("expires_at", None), ("expires_at", (NOW - timedelta(days=1)).isoformat()),
])
def test_malformed_descriptor(key, value):
    with pytest.raises(LimitedPrimaryError):
        RolloutDescriptor.from_data(descriptor(**{key: value}))


@pytest.mark.parametrize("size,accepted", [(0, False), (1, True), (99, True), (100, True), (101, False)])
def test_contract_count_boundary(size, accepted):
    d = descriptor(contracts={"T" + str(n): "sha256:" + "1" * 64 for n in range(size)})
    if accepted:
        assert RolloutDescriptor.from_data(d).to_data() == d
        assert model.request_identity(request(d))["contracts"] == d["contracts"]
    else:
        with pytest.raises(LimitedPrimaryError):
            RolloutDescriptor.from_data(d)
        with pytest.raises(LimitedPrimaryError):
            model.request_identity(request(d))


@pytest.mark.parametrize("n", [1, 99999, 100000])
def test_job_limit_boundaries(n):
    assert RolloutDescriptor.from_data(descriptor(max_new_jobs=n)).to_data()["max_new_jobs"] == n


@pytest.mark.parametrize("n", [1, 1023, 1024])
def test_concurrency_boundaries(n):
    assert RolloutDescriptor.from_data(descriptor(max_inflight=n, max_new_jobs=1024)).to_data()["max_inflight"] == n


def test_wire_and_immutability_boundaries(monkeypatch):
    d = descriptor()
    v = RolloutDescriptor.from_data(d)
    assert v.hash == digest(d)
    d["operations"].append("UPDATE")
    copy = v.to_data()
    copy["contracts"].clear()
    assert v.to_data()["operations"] == ["READ"] and v.to_data()["contracts"]
    for v in ([], {"extra": True}, None):
        with pytest.raises(LimitedPrimaryError):
            RolloutDescriptor.from_data(v)
    for v in ({"password": "do-not-print"}, {"x": float("nan")}, {"x": object()}):
        with pytest.raises(LimitedPrimaryError) as exc:
            model.canonical(v)
        assert "do-not-print" not in str(exc.value)
    cyclic = []
    cyclic.append(cyclic)
    with pytest.raises(LimitedPrimaryError):
        model.canonical(cyclic)
    monkeypatch.setattr(model, "MAX_BYTES", 4)
    assert model.canonical("aa") == b'"aa"'
    with pytest.raises(LimitedPrimaryError, match="wire.bytes"):
        model.canonical("aaa")
    for value in ("", "a\n", "*", 3):
        with pytest.raises(LimitedPrimaryError):
            model.text(value, "$.safe")
    assert model.text("a" * 256, "$.safe") == "a" * 256


@pytest.mark.parametrize("key,value", [("execution_id", ""), ("input_hash", "bad"), ("contracts", None), ("contracts", {"*": "bad"}), ("contracts", {"T": "bad"}), ("operation", "DELETE"), ("subject_id", "Bearer do-not-print")])
def test_request_rejection(key, value):
    with pytest.raises(LimitedPrimaryError):
        model.request_identity(request(descriptor(), **{key: value}))


def test_disabled_publish_idempotency_and_exact_artifact(h):
    result = h.publish()
    assert result["state"] == "DISABLED"
    assert h.publish() == result
    assert h.count("ae_nsl_limited_event") == 1
    assert h.assign()["backend"] == "PYTHON"
    h.d["max_new_jobs"] += 1
    with pytest.raises(LimitedPrimaryError, match="conflict"):
        h.publish()
    h.verify = lambda d: dict(artifact(d), core_commit="0" * 40)
    with pytest.raises(LimitedPrimaryError, match="artifact"):
        h.publish()


@pytest.mark.parametrize("key,value", [("tenant_id", "another"), ("skill_id", "OTHER"), ("skill_version", "2.0.0"), ("semantic_hash", "sha256:" + "0" * 64), ("package_hash", "sha256:" + "0" * 64), ("operation", "UPDATE"), ("contracts", {"OTHER": "sha256:" + "0" * 64})])
def test_outside_exact_cohort_preserves_python_owner(h, key, value):
    h.activate()
    r = request(h.d, **{key: value})
    owner = h.assign(r)
    assert owner["backend"] == "PYTHON" and owner["admission_sha256"] == model.PYTHON_WHEEL
    with pytest.raises(LimitedPrimaryError, match="owner"):
        h.ledger.authorize_native(h.d["rollout_id"], r, owner["owner_hash"])


@pytest.mark.parametrize("state", ["ASSIGNED", "RUNNING", "WAITING", "RECONCILIATION_REQUIRED", "COMPLETED", "FAILED", "CANCELLED"])
def test_restart_rollback_preserves_original_owner_and_evidence(h, state):
    h.activate()
    r = request(h.d)
    owner = h.assign(r)
    original = owner.copy()
    for target in ([] if state == "ASSIGNED" else ["RUNNING"] + ([] if state == "RUNNING" else [state])):
        changed = h.transition(r, owner, target)
        owner.update(changed)
    assert h.ledger.set_state(h.d["rollout_id"], expected_revision=2, active=False)["revision"] == 3
    h.ledger = h.reopen()
    h.now += timedelta(days=1)
    retry = h.assign(r)
    assert retry == owner
    assert retry["backend"] == "RUST" and retry["owner_hash"] == original["owner_hash"]
    assert h.assign()["backend"] == "PYTHON"
    if state in model.TERMINAL or state == "RECONCILIATION_REQUIRED":
        with pytest.raises(LimitedPrimaryError, match="lifecycle"):
            h.ledger.authorize_native(h.d["rollout_id"], r, owner["owner_hash"])
    else:
        assert h.ledger.authorize_native(h.d["rollout_id"], r, owner["owner_hash"])["state"] == state
    assert h.ledger.authorize_native(h.d["rollout_id"], r, owner["owner_hash"], delivery=True)["state"] == state


def test_rollback_does_not_promote_preexisting_python_owner(h):
    h.publish()
    r = request(h.d)
    owner = h.assign(r)
    h.ledger.set_state(h.d["rollout_id"], expected_revision=1, active=True)
    assert h.assign(r) == owner
    assert h.assign()["backend"] == "RUST"


@pytest.mark.parametrize("seconds,accepted", [(-1, False), (0, True), (1799, True), (1800, False), (1801, False)])
def test_activation_window(h, seconds, accepted):
    h.d["activated_from"] = NOW.isoformat()
    h.publish()
    h.now = NOW + timedelta(seconds=seconds)
    if accepted:
        h.ledger.set_state(h.d["rollout_id"], expected_revision=1, active=True)
        h.assign()
    else:
        with pytest.raises(LimitedPrimaryError, match="window"):
            h.ledger.set_state(h.d["rollout_id"], expected_revision=1, active=True)
        assert h.count("ae_nsl_limited_owner") == 0


def test_expired_selected_assignment_fails_without_python_fallback(h):
    h.activate()
    h.now = NOW + timedelta(minutes=30)
    with pytest.raises(LimitedPrimaryError, match="window"):
        h.assign()
    assert h.count("ae_nsl_limited_owner") == 0


def test_current_authorization_and_artifact_rejection_precede_mutation(h):
    h.activate()
    r = request(h.d)
    owner = h.assign(r)
    before = h.count("ae_nsl_limited_event")
    h.revoked = True
    for call in (lambda: h.assign(r), lambda: h.ledger.authorize_native(h.d["rollout_id"], r, owner["owner_hash"]), lambda: h.transition(r, owner, "RUNNING")):
        with pytest.raises(LimitedPrimaryError, match="current_authority"):
            call()
    h.revoked = False
    h.operator_revoked = True
    with pytest.raises(LimitedPrimaryError, match="operator_authority"):
        h.ledger.set_state(h.d["rollout_id"], expected_revision=2, active=False)
    h.verify = lambda d: None
    for call in (lambda: h.assign(), lambda: h.ledger.authorize_native(h.d["rollout_id"], r, owner["owner_hash"])):
        with pytest.raises(LimitedPrimaryError, match="artifact"):
            call()
    assert h.count("ae_nsl_limited_event") == before


def test_budget_never_falls_back_or_resets_total_after_completion(h):
    h.d.update(max_new_jobs=2, max_inflight=1)
    h.activate()
    for _ in range(2):
        r = request(h.d)
        owner = h.assign(r)
        with pytest.raises(LimitedPrimaryError, match="budget"):
            h.assign()
        owner.update(h.transition(r, owner, "RUNNING"))
        h.transition(r, owner, "COMPLETED")
    with pytest.raises(LimitedPrimaryError, match="budget"):
        h.assign()
    assert h.count("ae_nsl_limited_owner") == 2


@pytest.mark.parametrize("field", ["input_hash", "execution_id", "subject_id", "package_hash"])
def test_changed_request_cannot_take_same_business_owner(h, field):
    h.activate()
    r = request(h.d)
    h.assign(r)
    changed = dict(r, **{field: "sha256:" + "0" * 64 if field.endswith("hash") else "different"})
    with pytest.raises(LimitedPrimaryError, match="conflict"):
        h.assign(changed)
    assert h.count("ae_nsl_limited_owner") == 1


def test_execution_identity_unique_across_business_operations(h):
    h.d["max_inflight"] = 2
    h.activate()
    r = request(h.d)
    h.assign(r)
    with pytest.raises(LimitedPrimaryError, match="storage"):
        h.assign(dict(r, business_operation_id=str(uuid4())))
    assert h.count("ae_nsl_limited_owner") == 1


@pytest.mark.parametrize("column,value", [("state", "RUNNING"), ("version", 99), ("backend", "PYTHON"), ("owner_hash", "bad"), ("body", b"bad"), ("state_body", b"bad")])
def test_owner_tamper_denied_before_execution(h, column, value):
    h.activate()
    r = request(h.d)
    owner = h.assign(r)
    with h.engine.begin() as c:
        c.execute(sql("UPDATE ae_nsl_limited_owner SET " + column + "=:value"), dict(value=value))
    with pytest.raises(LimitedPrimaryError):
        h.ledger.authorize_native(h.d["rollout_id"], r, owner["owner_hash"])


@pytest.mark.parametrize("column,value", [("state", "ROLLED_BACK"), ("revision", 99), ("admitted_jobs", 0), ("last_event_hash", "bad"), ("event_sequence", 0), ("descriptor_hash", "bad"), ("body", b"bad")])
def test_rollout_tamper_denied(h, column, value):
    h.activate()
    h.assign()
    with h.engine.begin() as c:
        c.execute(sql("UPDATE ae_nsl_limited_rollout SET " + column + "=:value"), dict(value=value))
    with pytest.raises(LimitedPrimaryError):
        h.assign()


def test_missing_owner_wrong_owner_wrong_realm_and_key(h):
    h.activate()
    r = request(h.d)
    with pytest.raises(LimitedPrimaryError, match="owner"):
        h.ledger.authorize_native(h.d["rollout_id"], r, "bad")
    owner = h.assign(r)
    with pytest.raises(LimitedPrimaryError, match="owner"):
        h.ledger.authorize_native(h.d["rollout_id"], r, "bad")
    with pytest.raises(LimitedPrimaryError, match="integrity"):
        h.reopen(key=b"q" * 32).assign(h.d["rollout_id"], r)
    with pytest.raises(LimitedPrimaryError, match="not_found"):
        h.reopen(realm="production").assign(h.d["rollout_id"], r)
    assert owner["realm"] == "rehearsal"


def test_state_cas_and_irreversible_uncertain_commit(h):
    h.activate()
    r = request(h.d)
    owner = h.assign(r)
    with pytest.raises(LimitedPrimaryError, match="transition"):
        h.transition(r, owner, "COMPLETED")
    changed = h.transition(r, owner, "RUNNING")
    with pytest.raises(LimitedPrimaryError, match="transition"):
        h.transition(r, owner, "RUNNING")
    owner.update(changed)
    owner.update(h.transition(r, owner, "WAITING"))
    owner.update(h.transition(r, owner, "RUNNING"))
    owner.update(h.transition(r, owner, "RECONCILIATION_REQUIRED"))
    for state in ("ASSIGNED", "RUNNING", "COMPLETED", "FAILED", "CANCELLED"):
        with pytest.raises(LimitedPrimaryError, match="transition"):
            h.transition(r, owner, state)


def test_revision_cas_idempotent_switch_and_invalid_arguments(h):
    h.activate()
    assert h.ledger.set_state(h.d["rollout_id"], expected_revision=2, active=True)["revision"] == 2
    with pytest.raises(LimitedPrimaryError, match="revision"):
        h.ledger.set_state(h.d["rollout_id"], expected_revision=1, active=False)
    for revision, active in ((0, True), (True, True), (1, 1)):
        with pytest.raises(LimitedPrimaryError, match="transition"):
            h.ledger.set_state(h.d["rollout_id"], expected_revision=revision, active=active)
    r = request(h.d)
    owner = h.assign(r)
    with pytest.raises(LimitedPrimaryError, match="delivery"):
        h.ledger.authorize_native(h.d["rollout_id"], r, owner["owner_hash"], delivery=1)
    with pytest.raises(LimitedPrimaryError, match="version"):
        h.transition(r, dict(owner, version=True), "RUNNING")
    with pytest.raises(LimitedPrimaryError, match="owner"):
        h.transition(r, dict(owner, owner_hash="bad"), "RUNNING")


def test_dependency_errors_are_safe_and_atomic(h):
    with pytest.raises(LimitedPrimaryError, match="storage") as exc:
        with StorageBoundary():
            raise RuntimeError("password=do-not-print")
    assert "do-not-print" not in str(exc.value)
    h.sessions = lambda: (_ for _ in ()).throw(RuntimeError("private"))
    with pytest.raises(LimitedPrimaryError, match="storage"):
        h.reopen().publish(h.d)
    for changes in (dict(realm="bad"), dict(key=b"short"), dict(clock=None), dict(verify_artifact=None)):
        with pytest.raises(LimitedPrimaryError):
            h.reopen(**changes)


def test_full_audit_chain_detects_old_event_tamper(h):
    h.activate()
    h.assign()
    proof = h.ledger.audit(h.d["rollout_id"])
    assert proof["state"] == "ACTIVE" and proof["event_count"] == 3
    with h.engine.begin() as c:
        c.execute(sql("UPDATE ae_nsl_limited_event SET kind='tampered' WHERE sequence=1"))
    with pytest.raises(LimitedPrimaryError, match="audit"):
        h.ledger.audit(h.d["rollout_id"])


def test_callback_unexpected_errors_are_safe_before_any_write(h):
    def broken(*args):
        raise RuntimeError("password=do-not-print")
    for changes in (dict(authorize_operator=broken), dict(verify_artifact=broken)):
        with pytest.raises(LimitedPrimaryError, match="storage") as exc:
            h.reopen(**changes).publish(h.d)
        assert "do-not-print" not in str(exc.value)
    h.activate()
    with pytest.raises(LimitedPrimaryError, match="storage"):
        h.reopen(authorize_request=broken).assign(h.d["rollout_id"], request(h.d))
    assert h.count("ae_nsl_limited_owner") == 0
