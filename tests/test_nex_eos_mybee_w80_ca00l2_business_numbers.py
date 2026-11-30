from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
import nex_eos.business_numbers as business_numbers
from nex_eos import (
    BUSINESS_NUMBER_KINDS,
    BUSINESS_NUMBER_MARKERS,
    BUSINESS_NUMBER_SERIAL_MAX,
    BUSINESS_NUMBER_YEAR_BASIS,
    EOS_LEGAL_ENTITY_TABLE,
    EOS_NUMBER_COUNTER_TABLE,
    EOS_NUMBER_ENTITY_TABLE,
    EOS_NUMBER_ISSUE_TABLE,
    EOS_NUMBER_TENANT_TABLE,
    BusinessNumberProfileInput,
    EosBusinessNumberError,
    EosBusinessNumberService,
    format_business_number,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import create_engine, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from run_migrations import load_migrations

ROOT = Path(__file__).resolve().parents[1]
TENANT = "VO00"
COMPANY = "10000000-0000-4000-8000-000000000001"
SECOND_COMPANY = "10000000-0000-4000-8000-000000000002"
NOW = datetime(2026, 11, 30, 1, 2, 3, tzinfo=UTC)


@pytest.fixture()
def runtime():
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    for table in (
        EOS_LEGAL_ENTITY_TABLE,
        EOS_NUMBER_TENANT_TABLE,
        EOS_NUMBER_ENTITY_TABLE,
        EOS_NUMBER_COUNTER_TABLE,
        EOS_NUMBER_ISSUE_TABLE,
    ):
        table.create(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory.begin() as session:
        for company_id, code in ((COMPANY, "NVT"), (SECOND_COMPANY, "NVC")):
            session.execute(
                EOS_LEGAL_ENTITY_TABLE.insert().values(
                    tenant_id=TENANT,
                    company_id=company_id,
                    company_code=code,
                    name=code,
                    functional_currency="KRW",
                    presentation_currency="KRW",
                    business_timezone="Asia/Seoul",
                    status="ACTIVE",
                    effective_from=date(2026, 1, 1),
                    version=1,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
    service = EosBusinessNumberService(factory, clock=lambda: NOW)
    yield factory, service
    engine.dispose()


def _profile(company_id: str = COMPANY, entity_code: str = "NVT0"):
    return BusinessNumberProfileInput(
        tenant_id=TENANT,
        company_id=company_id,
        tenant_code=TENANT,
        entity_code=entity_code,
        business_timezone="Asia/Seoul",
    )


def _hash(value: str) -> str:
    return semantic_sha256_hash_ref({"value": value})


def test_profile_registration_is_explicit_immutable_and_replay_safe(runtime) -> None:
    _factory, service = runtime

    first = service.register_profile(_profile(), created_at=NOW)
    replay = service.register_profile(_profile(), created_at=NOW)
    second = service.register_profile(
        _profile(SECOND_COMPANY, "NVC0"), created_at=NOW
    )

    assert first == replay
    assert first["tenant_code"] == "VO00"
    assert first["entity_code"] == "NVT0"
    assert first["business_timezone"] == "Asia/Seoul"
    assert first["profile_hash"].startswith("sha256:")
    assert second["tenant_code"] == first["tenant_code"]
    assert second["entity_code"] == "NVC0"

    with pytest.raises(EosBusinessNumberError, match="different semantics"):
        service.register_profile(_profile(entity_code="DIFF"), created_at=NOW)


def test_profile_rejects_inactive_missing_and_conflicting_codes(runtime) -> None:
    factory, service = runtime
    with factory.begin() as session:
        session.execute(
            update(EOS_LEGAL_ENTITY_TABLE)
            .where(EOS_LEGAL_ENTITY_TABLE.c.company_id == SECOND_COMPANY)
            .values(status="INACTIVE")
        )

    with pytest.raises(EosBusinessNumberError) as inactive:
        service.register_profile(
            _profile(SECOND_COMPANY, "NVC0"), created_at=NOW
        )
    assert inactive.value.error_code == "EOS_NUMBER_COMPANY_NOT_ACTIVE"

    with pytest.raises(EosBusinessNumberError, match="active LegalEntity"):
        service.register_profile(
            _profile(str(uuid.uuid4()), "MISS"), created_at=NOW
        )

    service.register_profile(_profile(), created_at=NOW)
    with factory.begin() as session:
        session.execute(
            update(EOS_LEGAL_ENTITY_TABLE)
            .where(EOS_LEGAL_ENTITY_TABLE.c.company_id == SECOND_COMPANY)
            .values(status="ACTIVE")
        )
    with pytest.raises(EosBusinessNumberError, match="Tenant numbering code"):
        service.register_profile(
            BusinessNumberProfileInput(
                tenant_id=TENANT,
                company_id=SECOND_COMPANY,
                tenant_code="ZZZZ",
                entity_code="NVC0",
                business_timezone="Asia/Seoul",
            ),
            created_at=NOW,
        )


def test_all_number_kinds_use_one_readable_profile_and_separate_counters(runtime) -> None:
    _factory, service = runtime
    service.register_profile(_profile(), created_at=NOW)

    results = {}
    for kind in sorted(BUSINESS_NUMBER_KINDS):
        kwargs = {"fiscal_year": 2026} if kind == "POSTED_JOURNAL" else {}
        results[kind] = service.issue(
            tenant_id=TENANT,
            company_id=COMPANY,
            number_kind=kind,
            issuance_key=f"issue:{kind}",
            semantic_hash=_hash(kind),
            issued_at=NOW,
            **kwargs,
        )

    assert BUSINESS_NUMBER_MARKERS == {
        "BUSINESS_PROPOSAL": "BP",
        "SPEND_EXECUTION": "SE",
        "VOUCHER_CANDIDATE": "VC",
        "POSTED_JOURNAL": "JE",
    }
    assert BUSINESS_NUMBER_YEAR_BASIS["POSTED_JOURNAL"] == "FISCAL_YEAR"
    assert all(item["serial"] == 1 for item in results.values())
    assert {
        kind: item["business_number"] for kind, item in results.items()
    } == {
        "BUSINESS_PROPOSAL": "VO00-NVT0-BP-2026-000001",
        "SPEND_EXECUTION": "VO00-NVT0-SE-2026-000001",
        "VOUCHER_CANDIDATE": "VO00-NVT0-VC-2026-000001",
        "POSTED_JOURNAL": "VO00-NVT0-JE-2026-000001",
    }


def test_exact_replay_does_not_advance_counter_and_mismatch_fails(runtime) -> None:
    factory, service = runtime
    service.register_profile(_profile(), created_at=NOW)
    original = service.issue(
        tenant_id=TENANT,
        company_id=COMPANY,
        number_kind="BUSINESS_PROPOSAL",
        issuance_key="proposal:1",
        semantic_hash=_hash("same"),
    )
    replay = service.issue(
        tenant_id=TENANT,
        company_id=COMPANY,
        number_kind="BUSINESS_PROPOSAL",
        issuance_key="proposal:1",
        semantic_hash=_hash("same"),
    )

    assert replay == original
    with factory() as session:
        counter = session.execute(select(EOS_NUMBER_COUNTER_TABLE)).mappings().one()
        assert (counter["last_serial"], counter["version"]) == (1, 1)

    with pytest.raises(EosBusinessNumberError, match="different semantics"):
        service.issue(
            tenant_id=TENANT,
            company_id=COMPANY,
            number_kind="BUSINESS_PROPOSAL",
            issuance_key="proposal:1",
            semantic_hash=_hash("different"),
        )

    second = service.issue(
        tenant_id=TENANT,
        company_id=COMPANY,
        number_kind="BUSINESS_PROPOSAL",
        issuance_key="proposal:2",
        semantic_hash=_hash("second"),
    )
    assert second["serial"] == 2
    with factory() as session:
        counter = session.execute(select(EOS_NUMBER_COUNTER_TABLE)).mappings().one()
        assert (counter["last_serial"], counter["version"]) == (2, 2)


def test_calendar_year_uses_company_timezone_and_journal_requires_fiscal_year(
    runtime,
) -> None:
    _factory, service = runtime
    service.register_profile(_profile(), created_at=NOW)
    year_boundary = datetime(2026, 12, 31, 16, 0, tzinfo=UTC)

    proposal = service.issue(
        tenant_id=TENANT,
        company_id=COMPANY,
        number_kind="BUSINESS_PROPOSAL",
        issuance_key="proposal:new-year",
        semantic_hash=_hash("new-year"),
        issued_at=year_boundary,
    )
    assert proposal["counter_year"] == 2027
    assert proposal["business_number"] == "VO00-NVT0-BP-2027-000001"

    with pytest.raises(EosBusinessNumberError, match="fiscal_year is required"):
        service.issue(
            tenant_id=TENANT,
            company_id=COMPANY,
            number_kind="POSTED_JOURNAL",
            issuance_key="journal:no-year",
            semantic_hash=_hash("journal"),
        )
    with pytest.raises(EosBusinessNumberError, match="only valid"):
        service.issue(
            tenant_id=TENANT,
            company_id=COMPANY,
            number_kind="VOUCHER_CANDIDATE",
            issuance_key="voucher:fiscal-year",
            semantic_hash=_hash("voucher"),
            fiscal_year=2026,
        )


def test_caller_transaction_rollback_releases_uncommitted_number(runtime) -> None:
    factory, service = runtime
    service.register_profile(_profile(), created_at=NOW)

    with pytest.raises(RuntimeError, match="rollback"):
        with factory.begin() as session:
            issued = service.issue_in_session(
                session,
                tenant_id=TENANT,
                company_id=COMPANY,
                number_kind="SPEND_EXECUTION",
                issuance_key="execution:rollback",
                semantic_hash=_hash("rollback"),
            )
            assert issued["serial"] == 1
            raise RuntimeError("rollback")

    committed = service.issue(
        tenant_id=TENANT,
        company_id=COMPANY,
        number_kind="SPEND_EXECUTION",
        issuance_key="execution:committed",
        semantic_hash=_hash("committed"),
    )
    assert committed["serial"] == 1


def test_sequence_exhaustion_and_missing_profile_fail_closed(runtime) -> None:
    factory, service = runtime
    with pytest.raises(EosBusinessNumberError) as missing:
        service.issue(
            tenant_id=TENANT,
            company_id=COMPANY,
            number_kind="VOUCHER_CANDIDATE",
            issuance_key="voucher:missing-profile",
            semantic_hash=_hash("missing"),
        )
    assert missing.value.error_code == "EOS_NUMBER_PROFILE_NOT_FOUND"

    service.register_profile(_profile(), created_at=NOW)
    service.issue(
        tenant_id=TENANT,
        company_id=COMPANY,
        number_kind="VOUCHER_CANDIDATE",
        issuance_key="voucher:first",
        semantic_hash=_hash("first"),
    )
    with factory.begin() as session:
        session.execute(
            update(EOS_NUMBER_COUNTER_TABLE).values(
                last_serial=BUSINESS_NUMBER_SERIAL_MAX
            )
        )

    with pytest.raises(EosBusinessNumberError) as exhausted:
        service.issue(
            tenant_id=TENANT,
            company_id=COMPANY,
            number_kind="VOUCHER_CANDIDATE",
            issuance_key="voucher:exhausted",
            semantic_hash=_hash("exhausted"),
        )
    assert exhausted.value.error_code == "EOS_NUMBER_SEQUENCE_EXHAUSTED"


@pytest.mark.parametrize(
    ("kwargs", "message"),
    (
        (
            {
                "tenant_code": "TOO-LONG",
                "entity_code": "NVT0",
                "number_kind": "BUSINESS_PROPOSAL",
                "counter_year": 2026,
                "serial": 1,
            },
            "tenant_code",
        ),
        (
            {
                "tenant_code": "VO00",
                "entity_code": "NVT0",
                "number_kind": "UNKNOWN",
                "counter_year": 2026,
                "serial": 1,
            },
            "number_kind",
        ),
        (
            {
                "tenant_code": "VO00",
                "entity_code": "NVT0",
                "number_kind": "BUSINESS_PROPOSAL",
                "counter_year": 26,
                "serial": 1,
            },
            "four-digit year",
        ),
        (
            {
                "tenant_code": "VO00",
                "entity_code": "NVT0",
                "number_kind": "BUSINESS_PROPOSAL",
                "counter_year": 2026,
                "serial": 0,
            },
            "serial",
        ),
    ),
)
def test_format_rejects_invalid_identity_parts(kwargs, message) -> None:
    with pytest.raises(EosBusinessNumberError, match=message):
        format_business_number(**kwargs)


def test_profile_rejects_invalid_timezone_and_non_uuid_company(runtime) -> None:
    _factory, service = runtime
    with pytest.raises(EosBusinessNumberError, match="business_timezone"):
        service.register_profile(
            BusinessNumberProfileInput(
                tenant_id=TENANT,
                company_id=COMPANY,
                tenant_code=TENANT,
                entity_code="NVT0",
                business_timezone="Invalid/Timezone",
            )
        )
    with pytest.raises(EosBusinessNumberError, match="company_id"):
        service.register_profile(
            BusinessNumberProfileInput(
                tenant_id=TENANT,
                company_id="not-a-uuid",
                tenant_code=TENANT,
                entity_code="NVT0",
                business_timezone="Asia/Seoul",
            )
        )


@pytest.mark.parametrize(
    ("counter_year", "serial"),
    (
        (True, 1),
        ("not-a-year", 1),
        (2026, True),
        (2026, "not-a-serial"),
    ),
)
def test_format_rejects_non_numeric_year_and_serial(counter_year, serial) -> None:
    with pytest.raises(EosBusinessNumberError):
        format_business_number(
            tenant_code="VO00",
            entity_code="NVT0",
            number_kind="BUSINESS_PROPOSAL",
            counter_year=counter_year,
            serial=serial,
        )


@pytest.mark.parametrize(
    ("overrides", "message"),
    (
        ({"tenant_id": "bad tenant"}, "tenant_id"),
        ({"issuance_key": "bad key with spaces"}, "issuance_key"),
        ({"semantic_hash": "not-a-hash"}, "semantic_hash"),
        ({"issued_at": datetime(2026, 11, 30)}, "timezone-aware"),
    ),
)
def test_issue_rejects_malformed_stable_inputs(runtime, overrides, message) -> None:
    _factory, service = runtime
    service.register_profile(_profile(), created_at=NOW)
    values = {
        "tenant_id": TENANT,
        "company_id": COMPANY,
        "number_kind": "BUSINESS_PROPOSAL",
        "issuance_key": "proposal:valid",
        "semantic_hash": _hash("valid"),
        "issued_at": NOW,
    }
    values.update(overrides)

    with pytest.raises(EosBusinessNumberError, match=message):
        service.issue(**values)


def test_defensive_stored_timestamp_validation_is_fail_closed() -> None:
    with pytest.raises(EosBusinessNumberError, match="stored issued_at"):
        business_numbers._stored_instant("not-a-datetime")


class _FailingSessionFactory:
    def __init__(self, error: Exception) -> None:
        self._error = error

    def begin(self):
        raise self._error


@pytest.mark.parametrize(
    ("error", "expected_code", "retryable"),
    (
        (
            IntegrityError("statement", {}, RuntimeError("integrity")),
            "EOS_BUSINESS_NUMBER_CONFLICT",
            False,
        ),
        (
            SQLAlchemyError("database unavailable"),
            "EOS_BUSINESS_NUMBER_UNAVAILABLE",
            True,
        ),
    ),
)
def test_profile_persistence_errors_are_typed(error, expected_code, retryable) -> None:
    service = EosBusinessNumberService(_FailingSessionFactory(error))

    with pytest.raises(EosBusinessNumberError) as caught:
        service.register_profile(_profile(), created_at=NOW)

    assert caught.value.error_code == expected_code
    assert caught.value.retryable is retryable


@pytest.mark.parametrize(
    ("error", "expected_code", "retryable"),
    (
        (
            IntegrityError("statement", {}, RuntimeError("integrity")),
            "EOS_BUSINESS_NUMBER_CONFLICT",
            False,
        ),
        (
            SQLAlchemyError("database unavailable"),
            "EOS_BUSINESS_NUMBER_UNAVAILABLE",
            True,
        ),
    ),
)
def test_issue_persistence_errors_are_typed(error, expected_code, retryable) -> None:
    service = EosBusinessNumberService(_FailingSessionFactory(error))

    with pytest.raises(EosBusinessNumberError) as caught:
        service.issue(
            tenant_id=TENANT,
            company_id=COMPANY,
            number_kind="BUSINESS_PROPOSAL",
            issuance_key="proposal:persistence-error",
            semantic_hash=_hash("persistence-error"),
            issued_at=NOW,
        )

    assert caught.value.error_code == expected_code
    assert caught.value.retryable is retryable


def test_migration_uses_short_additive_tables_and_immutable_issue_ledger() -> None:
    path = (
        ROOT
        / "database/nex-eos/migrations/2555_eos_business_number_foundation.sql"
    )
    sql = path.read_text(encoding="utf-8")

    for table_name in (
        "eos_number_tenant",
        "eos_number_entity",
        "eos_number_counter",
        "eos_number_issue",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table_name}" in sql
        assert len(table_name) <= 24
    assert "trg_eos_number_issue_immutable" in sql
    assert "trg_eos_number_counter_no_delete" in sql
    assert "2555_eos_business_number_foundation" in sql
    migrations = load_migrations("nex-eos")
    versions = [migration.version for migration in migrations]
    assert versions.count("2555_eos_business_number_foundation") == 1
    admitted = migrations[versions.index("2555_eos_business_number_foundation")]
    assert admitted.path == path
