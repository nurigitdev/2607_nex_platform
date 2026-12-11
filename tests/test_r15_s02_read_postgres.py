"""Actual isolated PostgreSQL + native READ lifecycle; no production configuration."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import threading
from uuid import uuid4

import pytest

from test_r15_s02_postgres import server, pg
from test_r15_s02_rollout import NOW
from r15_s02_read_support import admission, case
from nex_nsl_production.model import canonical, LimitedPrimaryError
from nex_nsl_production.read_admission import TARGET
from nex_nsl_production.read_primary import execute_read


def prepare(pg, tmp_path, handler):
    a, _ = admission(tmp_path / "bundle")
    pg.d.update(skill_id=TARGET["skill_id"],skill_version=TARGET["skill_version"],semantic_hash=TARGET["semantic_hash"],package_hash=TARGET["package_hash"],contracts={TARGET["tool_id"]:TARGET["contract_hash"]},admission_sha256=a.digest,producer_commit=a.source,activated_from=NOW.isoformat(),expires_at=(NOW+timedelta(minutes=30)).isoformat(),max_new_jobs=10,max_inflight=1)
    pg.verify = a.verify_descriptor
    pg.activate()
    c = case()
    return dict(ledger=pg.ledger,admission=a,rollout_id=pg.d["rollout_id"],business_operation_id=str(uuid4()),job_bytes=canonical(c["job"]),package=c["package"],catalog_document=c["catalog_document"],verification_keys=c["verification_keys"],context_projection_hash=c["context_projection_hash"],handlers={TARGET["tool_id"]:handler})


def output(arguments):
    return dict(project_id=arguments["project_id"],revision=1,state="ACTIVE",work_set_hash="sha256:"+"b"*64)


def test_actual_postgresql_result_restart_and_rollback_delivery(pg, tmp_path):
    calls = []
    def provider(arguments): calls.append(arguments); return output(arguments)
    kwargs = prepare(pg, tmp_path, provider)
    first = execute_read(**kwargs)
    pg.ledger.set_state(pg.d["rollout_id"],expected_revision=2,active=False)
    pg.engine.dispose(); pg.ledger=pg.reopen();kwargs["ledger"]=pg.ledger
    assert execute_read(**kwargs) == first
    assert len(calls) == 1 and pg.count("ae_nsl_limited_read_result") == 1
    assert pg.ledger.audit(pg.d["rollout_id"])["state"] == "ROLLED_BACK"


def test_duplicate_native_processes_have_one_persisted_start_and_read(pg, tmp_path):
    calls = []
    def provider(arguments):
        calls.append(arguments)
        threading.Event().wait(.25)
        return output(arguments)
    kwargs = prepare(pg, tmp_path, provider)
    def run(_):
        try: return execute_read(**kwargs)
        except LimitedPrimaryError: return None
    with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(run,range(2)))
    assert any(r is not None for r in results)
    assert len(calls) == 1 and pg.count("ae_nsl_limited_read_result") == 1


def test_postgresql_result_transaction_failure_keeps_attempt_fenced(pg, tmp_path, monkeypatch):
    calls=[]
    def provider(arguments): calls.append(arguments); return output(arguments)
    kwargs=prepare(pg,tmp_path,provider)
    original=pg.ledger._event
    def fail(session,row,kind,value):
        if kind=="READ_RESULT": raise OSError("synthetic durable-store failure")
        return original(session,row,kind,value)
    monkeypatch.setattr(pg.ledger,"_event",fail)
    with pytest.raises(LimitedPrimaryError): execute_read(**kwargs)
    assert pg.count("ae_nsl_limited_read_result")==0
    with pytest.raises(LimitedPrimaryError): execute_read(**kwargs)
    assert len(calls)==1
