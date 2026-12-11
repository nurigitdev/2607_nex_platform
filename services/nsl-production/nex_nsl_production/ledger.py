"""Durable one-owner routing. No Runtime, provider, claim or fallback port exists."""
from __future__ import annotations

from datetime import UTC, datetime
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import text as sql

from .model import (
    CORE, PARITY, PYTHON_WHEEL, TERMINAL, TRANSITIONS,
    LimitedPrimaryError, RolloutDescriptor, canonical, digest, fail, instant,
    request_identity, text,
)


class StorageBoundary:
    def __enter__(self):
        return self

    def __exit__(self, kind, value, traceback):
        if kind is not None and issubclass(kind, Exception) and not issubclass(kind, LimitedPrimaryError):
            raise LimitedPrimaryError("$.ledger.storage") from None
        return False


def checked(call, *args):
    with StorageBoundary():
        return call(*args)


class RolloutLedger:
    def __init__(self, sessions, *, realm, key, authorize_operator, authorize_request, verify_artifact, clock=lambda: datetime.now(UTC)):
        if realm not in ("production", "rehearsal") or type(key) is not bytes or len(key) != 32:
            fail("$.ledger.configuration")
        if any(not callable(v) for v in (sessions, authorize_operator, authorize_request, verify_artifact, clock)):
            fail("$.ledger.dependencies")
        self.sessions = sessions
        self.realm = realm
        self.key = AESGCM(key)
        self.operator = authorize_operator
        self.authorize = authorize_request
        self.verify = verify_artifact
        self.clock = clock

    def _seal(self, value, label):
        nonce = os.urandom(12)
        return nonce + self.key.encrypt(nonce, canonical(value), canonical(dict(realm=self.realm, label=label)))

    def _open(self, body, label):
        try:
            raw = self.key.decrypt(bytes(body[:12]), bytes(body[12:]), canonical(dict(realm=self.realm, label=label)))
            return json.loads(raw)
        except Exception:
            raise LimitedPrimaryError("$.ledger.integrity") from None

    def _rollout(self, session, rollout_id, *, unpublished=False):
        text(rollout_id, "$.rollout.id")
        query = "SELECT * FROM ae_nsl_limited_rollout WHERE realm=:realm AND rollout_id=:id"
        if session.bind.dialect.name == "postgresql":
            query += " FOR UPDATE"
        row = session.execute(sql(query), dict(realm=self.realm, id=rollout_id)).mappings().one_or_none()
        if row is None:
            fail("$.rollout.not_found")
        descriptor = RolloutDescriptor.from_data(self._open(row["body"], "rollout:" + rollout_id))
        if descriptor.hash != row["descriptor_hash"]:
            fail("$.rollout.integrity")
        latest = session.execute(sql("SELECT * FROM ae_nsl_limited_event WHERE realm=:realm AND rollout_id=:id AND sequence=:sequence"), dict(realm=self.realm, id=rollout_id, sequence=row["event_sequence"])).mappings().one_or_none()
        if latest is None:
            if not unpublished or row["event_sequence"] != 0 or row["last_event_hash"] is not None or row["state"] != "DISABLED" or row["revision"] != 1 or row["admitted_jobs"] != 0:
                fail("$.rollout.history")
        else:
            event = self._open(latest["body"], "event:" + rollout_id + ":" + str(row["event_sequence"]))
            if digest(event) != latest["record_hash"] or latest["record_hash"] != row["last_event_hash"] or event["snapshot"] != self._snapshot(row) or event["sequence"] != row["event_sequence"] or event["rollout_id"] != rollout_id or event["realm"] != self.realm or event["kind"] != latest["kind"] or event["previous_hash"] != latest["previous_hash"]:
                fail("$.rollout.history")
        return row, descriptor

    @staticmethod
    def _snapshot(row):
        return {name: row[name] for name in ("revision", "state", "admitted_jobs", "descriptor_hash")}

    def _artifact(self, descriptor):
        d = descriptor.to_data()
        expected = dict(admission_sha256=d["admission_sha256"], producer_commit=d["producer_commit"], core_commit=CORE, parity_lock_sha256=PARITY, python_wheel_sha256=PYTHON_WHEEL)
        if checked(self.verify, d) != expected:
            fail("$.rollout.artifact")

    def _event(self, session, row, kind, body):
        sequence = row["event_sequence"] + 1
        current = session.execute(sql("SELECT * FROM ae_nsl_limited_rollout WHERE realm=:realm AND rollout_id=:id"), dict(realm=self.realm, id=row["rollout_id"])).mappings().one()
        event = dict(realm=self.realm, rollout_id=row["rollout_id"], sequence=sequence, kind=kind, previous_hash=row["last_event_hash"], snapshot=self._snapshot(current), value=body)
        h = digest(event)
        params = dict(realm=self.realm, id=row["rollout_id"], sequence=sequence, kind=kind, hash=h, previous=row["last_event_hash"], body=self._seal(event, "event:" + row["rollout_id"] + ":" + str(sequence)))
        session.execute(sql("INSERT INTO ae_nsl_limited_event(realm,rollout_id,sequence,kind,record_hash,previous_hash,body)VALUES(:realm,:id,:sequence,:kind,:hash,:previous,:body)"), params)
        session.execute(sql("UPDATE ae_nsl_limited_rollout SET event_sequence=:sequence,last_event_hash=:hash WHERE realm=:realm AND rollout_id=:id"), params)

    def publish(self, value):
        descriptor = RolloutDescriptor.from_data(value)
        d = descriptor.to_data()
        authority = text(checked(self.operator, "PUBLISH", d["rollout_id"]), "$.rollout.operator")
        self._artifact(descriptor)
        with StorageBoundary(), self.sessions() as session, session.begin():
            session.execute(sql("INSERT INTO ae_nsl_limited_rollout(realm,rollout_id,revision,state,descriptor_hash,body)VALUES(:realm,:id,1,'DISABLED',:hash,:body)ON CONFLICT(realm,rollout_id)DO NOTHING"), dict(realm=self.realm, id=d["rollout_id"], hash=descriptor.hash, body=self._seal(d, "rollout:" + d["rollout_id"])))
            row, stored = self._rollout(session, d["rollout_id"], unpublished=True)
            if stored.hash != descriptor.hash:
                fail("$.rollout.conflict")
            if row["event_sequence"] == 0:
                self._event(session, row, "PUBLISHED_DISABLED", dict(authority=authority, descriptor_hash=descriptor.hash))
            return dict(rollout_id=d["rollout_id"], revision=row["revision"], state=row["state"], descriptor_hash=descriptor.hash)

    def set_state(self, rollout_id, *, expected_revision, active):
        if type(active) is not bool or type(expected_revision) is not int or expected_revision < 1:
            fail("$.rollout.transition")
        action = "ACTIVATE" if active else "ROLLBACK"
        authority = text(checked(self.operator, action, rollout_id), "$.rollout.operator")
        with StorageBoundary(), self.sessions() as session, session.begin():
            row, descriptor = self._rollout(session, rollout_id)
            if row["revision"] != expected_revision:
                fail("$.rollout.revision")
            if active:
                self._artifact(descriptor)
                d = descriptor.to_data()
                if not instant(d["activated_from"]) <= instant(self.clock()) < instant(d["expires_at"]):
                    fail("$.rollout.window")
            state = "ACTIVE" if active else "ROLLED_BACK"
            if row["state"] == state:
                return dict(rollout_id=rollout_id, revision=expected_revision, state=state)
            changed = session.execute(sql("UPDATE ae_nsl_limited_rollout SET state=:state,revision=revision+1 WHERE realm=:realm AND rollout_id=:id AND revision=:revision"), dict(realm=self.realm, id=rollout_id, state=state, revision=expected_revision))
            if changed.rowcount != 1:
                fail("$.rollout.revision")
            self._event(session, row, action, dict(authority=authority, revision=expected_revision + 1))
            return dict(rollout_id=rollout_id, revision=expected_revision + 1, state=state)

    def _owner(self, session, request):
        query = "SELECT * FROM ae_nsl_limited_owner WHERE realm=:realm AND tenant_id=:tenant AND business_operation_id=:business"
        if session.bind.dialect.name == "postgresql":
            query += " FOR UPDATE"
        row = session.execute(sql(query), dict(realm=self.realm, tenant=request["tenant_id"], business=request["business_operation_id"])).mappings().one_or_none()
        if row is None:
            return None, None
        body = self._open(row["body"], "owner:" + request["tenant_id"] + ":" + request["business_operation_id"])
        if row["owner_hash"] != digest(body) or row["request_hash"] != digest(request) or body["request"] != request or row["execution_id"] != request["execution_id"] or row["backend"] != body["backend"] or row["rollout_id"] != body["rollout_id"] or row["rollout_revision"] != body["rollout_revision"]:
            fail("$.assignment.conflict")
        state = self._open(row["state_body"], "state:" + row["owner_hash"])
        if state != dict(owner_hash=row["owner_hash"], state=row["state"], version=row["version"]):
            fail("$.assignment.integrity")
        return row, body

    def assign(self, rollout_id, request):
        request = request_identity(request)
        checked(self.authorize, request)
        with StorageBoundary(), self.sessions() as session, session.begin():
            rollout, descriptor = self._rollout(session, rollout_id)
            existing, body = self._owner(session, request)
            if existing is not None:
                if existing["rollout_id"] != rollout_id:
                    fail("$.assignment.owner")
                return dict(body, state=existing["state"], version=existing["version"], owner_hash=existing["owner_hash"])
            native = descriptor.contains(request) and rollout["state"] == "ACTIVE"
            if native:
                d = descriptor.to_data()
                if not instant(d["activated_from"]) <= instant(self.clock()) < instant(d["expires_at"]):
                    fail("$.assignment.window")
                self._artifact(descriptor)
                active = session.execute(sql("SELECT count(*) FROM ae_nsl_limited_owner WHERE realm=:realm AND rollout_id=:id AND backend='RUST'AND state NOT IN ('COMPLETED','FAILED','CANCELLED')"), dict(realm=self.realm, id=rollout_id)).scalar_one()
                if rollout["admitted_jobs"] >= d["max_new_jobs"] or active >= d["max_inflight"]:
                    fail("$.assignment.budget")
            body = dict(schema_version="nex.nsl.runtime-owner/1.0", realm=self.realm, rollout_id=rollout_id, rollout_revision=rollout["revision"], backend="RUST" if native else "PYTHON", descriptor_hash=descriptor.hash, request=request, admission_sha256=descriptor.to_data()["admission_sha256"] if native else PYTHON_WHEEL, producer_commit=descriptor.to_data()["producer_commit"] if native else "d53658ec2ab0b42e995fe0ebe80badd53218feec")
            h = digest(body)
            session.execute(sql("INSERT INTO ae_nsl_limited_owner(realm,tenant_id,business_operation_id,execution_id,rollout_id,rollout_revision,backend,request_hash,owner_hash,body,state,version,state_body)VALUES(:realm,:tenant,:business,:execution,:id,:revision,:backend,:request_hash,:owner_hash,:body,'ASSIGNED',1,:state_body)"), dict(realm=self.realm, tenant=request["tenant_id"], business=request["business_operation_id"], execution=request["execution_id"], id=rollout_id, revision=rollout["revision"], backend=body["backend"], request_hash=digest(request), owner_hash=h, body=self._seal(body, "owner:" + request["tenant_id"] + ":" + request["business_operation_id"]), state_body=self._seal(dict(owner_hash=h, state="ASSIGNED", version=1), "state:" + h)))
            if native:
                session.execute(sql("UPDATE ae_nsl_limited_rollout SET admitted_jobs=admitted_jobs+1 WHERE realm=:realm AND rollout_id=:id"), dict(realm=self.realm, id=rollout_id))
            self._event(session, rollout, "OWNER_ASSIGNED", dict(owner_hash=h, backend=body["backend"]))
            return dict(body, state="ASSIGNED", version=1, owner_hash=h)

    def authorize_native(self, rollout_id, request, owner_hash, *, delivery=False):
        if type(delivery) is not bool:
            fail("$.assignment.delivery")
        request = request_identity(request)
        checked(self.authorize, request)
        with StorageBoundary(), self.sessions() as session, session.begin():
            _, descriptor = self._rollout(session, rollout_id)
            row, body = self._owner(session, request)
            if row is None or row["backend"] != "RUST" or row["rollout_id"] != rollout_id or row["owner_hash"] != owner_hash or body["descriptor_hash"] != descriptor.hash:
                fail("$.assignment.owner")
            self._artifact(descriptor)
            if not delivery and row["state"] in ("RECONCILIATION_REQUIRED", *TERMINAL):
                fail("$.assignment.lifecycle")
            return dict(body, state=row["state"], version=row["version"], owner_hash=row["owner_hash"])

    def transition(self, rollout_id, request, owner_hash, *, expected_version, state, evidence_ref):
        request = request_identity(request)
        checked(self.authorize, request)
        text(evidence_ref, "$.assignment.evidence")
        if type(expected_version) is not int or expected_version < 1:
            fail("$.assignment.version")
        with StorageBoundary(), self.sessions() as session, session.begin():
            rollout, descriptor = self._rollout(session, rollout_id)
            row, body = self._owner(session, request)
            if row is None or row["backend"] != "RUST" or row["rollout_id"] != rollout_id or row["owner_hash"] != owner_hash or body["descriptor_hash"] != descriptor.hash:
                fail("$.assignment.owner")
            if row["version"] != expected_version or not isinstance(state, str) or state not in TRANSITIONS[row["state"]]:
                fail("$.assignment.transition")
            changed = session.execute(sql("UPDATE ae_nsl_limited_owner SET state=:state,version=version+1,state_body=:state_body WHERE realm=:realm AND tenant_id=:tenant AND business_operation_id=:business AND version=:version"), dict(realm=self.realm, tenant=request["tenant_id"], business=request["business_operation_id"], state=state, version=expected_version, state_body=self._seal(dict(owner_hash=owner_hash, state=state, version=expected_version + 1), "state:" + owner_hash)))
            if changed.rowcount != 1:
                fail("$.assignment.version")
            self._event(session, rollout, "OWNER_STATE", dict(owner_hash=owner_hash, state=state, version=expected_version + 1, evidence_ref=evidence_ref))
            return dict(state=state, version=expected_version + 1)

    def audit(self, rollout_id):
        text(checked(self.operator, "AUDIT", rollout_id), "$.rollout.operator")
        with StorageBoundary(), self.sessions() as session, session.begin():
            row, _ = self._rollout(session, rollout_id)
            query = session.execute(sql("SELECT * FROM ae_nsl_limited_event WHERE realm=:realm AND rollout_id=:id ORDER BY sequence"), dict(realm=self.realm, id=rollout_id), execution_options={"stream_results": True})
            count, previous = 0, None
            for event in query.mappings():
                count += 1
                value = self._open(event["body"], "event:" + rollout_id + ":" + str(count))
                if event["sequence"] != count or value["sequence"] != count or event["kind"] != value["kind"] or event["previous_hash"] != previous or value["previous_hash"] != previous or event["record_hash"] != digest(value) or value["rollout_id"] != rollout_id or value["realm"] != self.realm:
                    fail("$.rollout.audit")
                previous = event["record_hash"]
            if count != row["event_sequence"] or previous != row["last_event_hash"]:
                fail("$.rollout.audit")
            return dict(rollout_id=rollout_id, revision=row["revision"], state=row["state"], event_count=count, last_event_hash=previous)
