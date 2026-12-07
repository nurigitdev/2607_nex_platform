from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref
from sqlalchemy import (
    JSON,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .accounting_periods import (
    AccountingPeriodInput,
    SqlAlchemyEosAccountingPeriodRepository,
)
from .business_numbers import BusinessNumberProfileInput, EosBusinessNumberService
from .business_transactions import EOS_METADATA
from .fx_rates import FxRatePolicyInput, SqlAlchemyEosFxRateRepository, fx_policy_hash
from .legal_entities import LegalEntityInput, SqlAlchemyEosLegalEntityRepository
from .projects import NvtProjectInput, SqlAlchemyEosProjectRepository
from .tenant_business_foundation_coa import provision_approved_coa
from .tenant_business_foundation_profile import TenantBusinessFoundationProfile

TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE = "tenant:foundation:admin"
TENANT_BUSINESS_FOUNDATION_READ_SCOPE = "tenant:foundation:read"
FOUNDATION_STEPS = (
    "LEGAL_ENTITY",
    "DEFAULT_NVT",
    "BUSINESS_NUMBERING",
    "ACCOUNTING_PERIOD",
    "APPROVED_COA",
    "APPROVED_FX_POLICY",
    "D12_SOURCE_ADMISSION",
    "APPROVAL_POLICY_BOUNDARY",
)

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}$")
_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")

EOS_TENANT_BUSINESS_FOUNDATION_TABLE = Table(
    "eos_tenant_business_foundation",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("foundation_id", Uuid(as_uuid=False), primary_key=True),
    Column("company_id", Uuid(as_uuid=False), nullable=False),
    Column("profile_id", String(128), nullable=False),
    Column("profile_version", Integer, nullable=False),
    Column("profile_digest", String(71), nullable=False),
    Column("request_hash", String(71), nullable=False),
    Column("state", String(32), nullable=False),
    Column("last_completed_step", String(64), nullable=True),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id", "company_id", name="ux_eos_tenant_foundation_company"
    ),
    CheckConstraint(
        "state IN ('PROVISIONING', 'PARTIAL', 'FOUNDATION_READY', 'FAILED')",
        name="ck_eos_tenant_foundation_state",
    ),
    CheckConstraint("version > 0", name="ck_eos_tenant_foundation_version"),
)
Index(
    "ix_eos_tenant_foundation_state",
    EOS_TENANT_BUSINESS_FOUNDATION_TABLE.c.tenant_id,
    EOS_TENANT_BUSINESS_FOUNDATION_TABLE.c.state,
    EOS_TENANT_BUSINESS_FOUNDATION_TABLE.c.updated_at,
)

EOS_TENANT_FOUNDATION_STEP_TABLE = Table(
    "eos_tenant_foundation_step",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("foundation_id", Uuid(as_uuid=False), primary_key=True),
    Column("step_code", String(64), primary_key=True),
    Column("step_hash", String(71), nullable=False),
    Column("resource_ref", String(256), nullable=False),
    Column("receipt_json", JSON, nullable=False),
    Column("completed_at", DateTime(timezone=True), nullable=False),
)


class TenantBusinessFoundationError(RuntimeError):
    def __init__(
        self,
        error_code: str,
        detail: str,
        *,
        status_code: int,
        retryable: bool = False,
    ) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        self.retryable = retryable
        super().__init__(detail)


class SqlAlchemyTenantBusinessFoundationRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def begin(
        self,
        *,
        tenant_id: str,
        foundation_id: str,
        company_id: str,
        profile: TenantBusinessFoundationProfile,
        request_hash: str,
    ) -> dict[str, Any]:
        now = datetime.now(UTC)
        record = {
            "tenant_id": _scoped_id("tenant_id", tenant_id),
            "foundation_id": _uuid("foundation_id", foundation_id),
            "company_id": _uuid("company_id", company_id),
            "profile_id": profile.profile_id,
            "profile_version": profile.profile_version,
            "profile_digest": profile.profile_digest,
            "request_hash": request_hash,
            "state": "PROVISIONING",
            "last_completed_step": None,
            "version": 1,
            "created_at": now,
            "updated_at": now,
        }
        try:
            with self._session_factory.begin() as session:
                existing = self._foundation(
                    session,
                    tenant_id=record["tenant_id"],
                    foundation_id=record["foundation_id"],
                )
                if existing is not None:
                    self._require_same_request(existing, record)
                    return _wire(existing)
                by_company = (
                    session.execute(
                        select(EOS_TENANT_BUSINESS_FOUNDATION_TABLE).where(
                            EOS_TENANT_BUSINESS_FOUNDATION_TABLE.c.tenant_id
                            == record["tenant_id"],
                            EOS_TENANT_BUSINESS_FOUNDATION_TABLE.c.company_id
                            == record["company_id"],
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if by_company is not None:
                    raise _conflict("company is bound to another foundation identity")
                session.execute(
                    EOS_TENANT_BUSINESS_FOUNDATION_TABLE.insert().values(**record)
                )
        except TenantBusinessFoundationError:
            raise
        except IntegrityError as exc:
            raise _conflict("foundation identity already exists") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        return _wire(record)

    def record_step(
        self,
        *,
        tenant_id: str,
        foundation_id: str,
        step_code: str,
        resource_ref: str,
        receipt: Mapping[str, Any],
    ) -> None:
        if step_code not in FOUNDATION_STEPS:
            raise _invalid("step_code", "is not admitted")
        normalized_receipt = _wire(receipt)
        step_hash = semantic_sha256_hash_ref(normalized_receipt)
        now = datetime.now(UTC)
        try:
            with self._session_factory.begin() as session:
                foundation = self._required_foundation(
                    session, tenant_id=tenant_id, foundation_id=foundation_id
                )
                existing = (
                    session.execute(
                        select(EOS_TENANT_FOUNDATION_STEP_TABLE).where(
                            EOS_TENANT_FOUNDATION_STEP_TABLE.c.tenant_id
                            == foundation["tenant_id"],
                            EOS_TENANT_FOUNDATION_STEP_TABLE.c.foundation_id
                            == foundation["foundation_id"],
                            EOS_TENANT_FOUNDATION_STEP_TABLE.c.step_code == step_code,
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if existing is not None:
                    if (
                        existing["step_hash"] != step_hash
                        or existing["resource_ref"] != resource_ref
                    ):
                        raise _conflict(f"{step_code} replay has different semantics")
                    return
                session.execute(
                    EOS_TENANT_FOUNDATION_STEP_TABLE.insert().values(
                        tenant_id=foundation["tenant_id"],
                        foundation_id=foundation["foundation_id"],
                        step_code=step_code,
                        step_hash=step_hash,
                        resource_ref=_text("resource_ref", resource_ref, 256),
                        receipt_json=normalized_receipt,
                        completed_at=now,
                    )
                )
                session.execute(
                    update(EOS_TENANT_BUSINESS_FOUNDATION_TABLE)
                    .where(
                        EOS_TENANT_BUSINESS_FOUNDATION_TABLE.c.tenant_id
                        == foundation["tenant_id"],
                        EOS_TENANT_BUSINESS_FOUNDATION_TABLE.c.foundation_id
                        == foundation["foundation_id"],
                    )
                    .values(
                        state="PROVISIONING",
                        last_completed_step=step_code,
                        version=int(foundation["version"]) + 1,
                        updated_at=now,
                    )
                )
        except TenantBusinessFoundationError:
            raise
        except IntegrityError as exc:
            raise _conflict(f"{step_code} step identity conflicts") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def mark_state(
        self,
        *,
        tenant_id: str,
        foundation_id: str,
        state: str,
    ) -> dict[str, Any]:
        if state not in {"PARTIAL", "FOUNDATION_READY", "FAILED"}:
            raise _invalid("state", "is not a terminal checkpoint state")
        now = datetime.now(UTC)
        try:
            with self._session_factory.begin() as session:
                foundation = self._required_foundation(
                    session, tenant_id=tenant_id, foundation_id=foundation_id
                )
                if foundation["state"] == "FOUNDATION_READY" and state != foundation["state"]:
                    raise _conflict("ready foundation cannot move backward")
                session.execute(
                    update(EOS_TENANT_BUSINESS_FOUNDATION_TABLE)
                    .where(
                        EOS_TENANT_BUSINESS_FOUNDATION_TABLE.c.tenant_id
                        == foundation["tenant_id"],
                        EOS_TENANT_BUSINESS_FOUNDATION_TABLE.c.foundation_id
                        == foundation["foundation_id"],
                    )
                    .values(
                        state=state,
                        version=int(foundation["version"]) + 1,
                        updated_at=now,
                    )
                )
        except TenantBusinessFoundationError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        return self.get(tenant_id=tenant_id, foundation_id=foundation_id)

    def get(self, *, tenant_id: str, foundation_id: str) -> dict[str, Any]:
        try:
            with self._session_factory() as session:
                foundation = self._required_foundation(
                    session, tenant_id=tenant_id, foundation_id=foundation_id
                )
                steps = (
                    session.execute(
                        select(EOS_TENANT_FOUNDATION_STEP_TABLE)
                        .where(
                            EOS_TENANT_FOUNDATION_STEP_TABLE.c.tenant_id
                            == foundation["tenant_id"],
                            EOS_TENANT_FOUNDATION_STEP_TABLE.c.foundation_id
                            == foundation["foundation_id"],
                        )
                        .order_by(EOS_TENANT_FOUNDATION_STEP_TABLE.c.completed_at)
                    )
                    .mappings()
                    .all()
                )
        except TenantBusinessFoundationError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        completed = {str(item["step_code"]) for item in steps}
        return {
            "schema_version": "eos_tenant_business_foundation.v1",
            **_wire(foundation),
            "steps": [_wire(item) for item in steps],
            "missing_steps": [item for item in FOUNDATION_STEPS if item not in completed],
        }

    @staticmethod
    def _foundation(
        session: Session, *, tenant_id: str, foundation_id: str
    ) -> Mapping[str, Any] | None:
        return (
            session.execute(
                select(EOS_TENANT_BUSINESS_FOUNDATION_TABLE).where(
                    EOS_TENANT_BUSINESS_FOUNDATION_TABLE.c.tenant_id
                    == _scoped_id("tenant_id", tenant_id),
                    EOS_TENANT_BUSINESS_FOUNDATION_TABLE.c.foundation_id
                    == _uuid("foundation_id", foundation_id),
                )
            )
            .mappings()
            .one_or_none()
        )

    @classmethod
    def _required_foundation(
        cls, session: Session, *, tenant_id: str, foundation_id: str
    ) -> Mapping[str, Any]:
        found = cls._foundation(
            session, tenant_id=tenant_id, foundation_id=foundation_id
        )
        if found is None:
            raise TenantBusinessFoundationError(
                "EOS_FOUNDATION_NOT_FOUND",
                "Tenant business foundation was not found",
                status_code=404,
            )
        return found

    @staticmethod
    def _require_same_request(
        existing: Mapping[str, Any], expected: Mapping[str, Any]
    ) -> None:
        for field in (
            "company_id",
            "profile_id",
            "profile_version",
            "profile_digest",
            "request_hash",
        ):
            if existing[field] != expected[field]:
                raise _conflict("foundation replay has different semantics")


class EosTenantBusinessFoundationCoordinator:
    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        repository_root: Path,
        profile: TenantBusinessFoundationProfile,
    ) -> None:
        self._session_factory = session_factory
        self._repository_root = repository_root.resolve()
        self._profile = profile
        self._repository = SqlAlchemyTenantBusinessFoundationRepository(
            session_factory
        )

    def provision(
        self,
        *,
        tenant_id: str,
        requester_subject_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        request = _provision_request(
            tenant_id=tenant_id,
            requester_subject_id=requester_subject_id,
            payload=payload,
            profile=self._profile,
        )
        self._repository.begin(
            tenant_id=request["tenant_id"],
            foundation_id=request["foundation_id"],
            company_id=request["company_id"],
            profile=self._profile,
            request_hash=request["request_hash"],
        )
        current = self._repository.get(
            tenant_id=request["tenant_id"], foundation_id=request["foundation_id"]
        )
        if current["state"] == "FOUNDATION_READY":
            return current
        try:
            for step_code, resource_ref, operation in self._steps(request):
                operation_result = operation()
                self._repository.record_step(
                    tenant_id=request["tenant_id"],
                    foundation_id=request["foundation_id"],
                    step_code=step_code,
                    resource_ref=resource_ref,
                    receipt=operation_result,
                )
        except Exception as exc:
            current = self._repository.get(
                tenant_id=request["tenant_id"],
                foundation_id=request["foundation_id"],
            )
            if current["state"] != "FOUNDATION_READY":
                self._repository.mark_state(
                    tenant_id=request["tenant_id"],
                    foundation_id=request["foundation_id"],
                    state="PARTIAL",
                )
            if isinstance(exc, TenantBusinessFoundationError):
                raise
            raise TenantBusinessFoundationError(
                "EOS_FOUNDATION_STEP_FAILED",
                f"{type(exc).__name__}: {exc}",
                status_code=int(getattr(exc, "status_code", 503)),
                retryable=bool(getattr(exc, "retryable", True)),
            ) from exc
        projection = self._repository.get(
            tenant_id=request["tenant_id"], foundation_id=request["foundation_id"]
        )
        if projection["missing_steps"]:
            raise TenantBusinessFoundationError(
                "EOS_FOUNDATION_INCOMPLETE",
                "mandatory foundation steps remain incomplete",
                status_code=503,
                retryable=True,
            )
        return self._repository.mark_state(
            tenant_id=request["tenant_id"],
            foundation_id=request["foundation_id"],
            state="FOUNDATION_READY",
        )

    def get(self, *, tenant_id: str, foundation_id: str) -> dict[str, Any]:
        return self._repository.get(
            tenant_id=tenant_id, foundation_id=foundation_id
        )

    def _steps(
        self, request: Mapping[str, Any]
    ) -> tuple[tuple[str, str, Callable[[], Mapping[str, Any]]], ...]:
        tenant_id = str(request["tenant_id"])
        company_id = str(request["company_id"])
        return (
            (
                "LEGAL_ENTITY",
                f"eos.legal-entity:{company_id}",
                lambda: self._legal_entity(request),
            ),
            (
                "DEFAULT_NVT",
                f"eos.nvt-project:{tenant_id}:DEFAULT",
                lambda: self._default_nvt(request),
            ),
            (
                "BUSINESS_NUMBERING",
                f"eos.business-number-profile:{company_id}",
                lambda: self._numbering(request),
            ),
            (
                "ACCOUNTING_PERIOD",
                f"eos.accounting-period:{request['initial_period']['period_id']}",
                lambda: self._accounting_period(request),
            ),
            (
                "APPROVED_COA",
                f"eos.coa-adoption:{company_id}",
                lambda: provision_approved_coa(
                    session_factory=self._session_factory,
                    repository_root=self._repository_root,
                    profile=self._profile,
                    tenant_id=tenant_id,
                    company_id=company_id,
                    effective_from=request["effective_from"],
                    requester_subject_id=str(request["requester_subject_id"]),
                ),
            ),
            (
                "APPROVED_FX_POLICY",
                f"eos.fx-policy:{company_id}:USD-KRW",
                lambda: self._fx_policy(request),
            ),
            (
                "D12_SOURCE_ADMISSION",
                "mybee.d12:required-five",
                self._d12_admission,
            ),
            (
                "APPROVAL_POLICY_BOUNDARY",
                f"eos.approval-policy-boundary:{tenant_id}",
                self._approval_policy_boundary,
            ),
        )

    def _legal_entity(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
        repository = SqlAlchemyEosLegalEntityRepository(self._session_factory)
        expected = LegalEntityInput(
            tenant_id=str(request["tenant_id"]),
            company_id=str(request["company_id"]),
            company_code=str(request["company_code"]),
            name=str(request["company_name"]),
            functional_currency=str(request["functional_currency"]),
            presentation_currency=str(request["presentation_currency"]),
            business_timezone=str(request["business_timezone"]),
            effective_from=request["effective_from"],
        )
        existing = repository.get_legal_entity(
            tenant_id=expected.tenant_id, company_id=expected.company_id
        )
        if existing is None:
            existing = repository.create_legal_entity(expected)
        semantics = {
            "tenant_id": expected.tenant_id,
            "company_id": expected.company_id,
            "company_code": expected.company_code,
            "name": expected.name,
            "functional_currency": expected.functional_currency,
            "presentation_currency": expected.presentation_currency,
            "business_timezone": expected.business_timezone,
            "status": "ACTIVE",
            "effective_from": expected.effective_from,
            "version": 1,
        }
        if any(existing.get(key) != value for key, value in semantics.items()):
            raise _conflict("LegalEntity replay has different semantics")
        return {**_wire(semantics), "resource_version": existing["version"]}

    def _default_nvt(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
        repository = SqlAlchemyEosProjectRepository(self._session_factory)
        tenant_id = str(request["tenant_id"])
        profile = self._profile.value["default_nvt"]
        assert isinstance(profile, Mapping)
        expected_id = _stable_id("default-nvt", tenant_id)
        found = next(
            (
                item
                for item in repository.list_nvt_projects(
                    tenant_id=tenant_id, limit=100
                )
                if item["nvt_project_code"] == profile["code"]
            ),
            None,
        )
        if found is None:
            found = repository.create_nvt_project(
                NvtProjectInput(
                    tenant_id=tenant_id,
                    nvt_project_id=expected_id,
                    nvt_project_code=str(profile["code"]),
                    name=str(profile["name"]),
                )
            )
        if (
            found["nvt_project_id"] != expected_id
            or found["name"] != profile["name"]
            or found["status"] != "ACTIVE"
        ):
            raise _conflict("default NVT replay has different semantics")
        return {
            "tenant_id": tenant_id,
            "nvt_project_id": expected_id,
            "nvt_project_code": profile["code"],
            "status": "ACTIVE",
        }

    def _numbering(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
        return EosBusinessNumberService(self._session_factory).register_profile(
            BusinessNumberProfileInput(
                tenant_id=str(request["tenant_id"]),
                company_id=str(request["company_id"]),
                tenant_code=str(request["tenant_code"]),
                entity_code=str(request["entity_code"]),
                business_timezone=str(request["business_timezone"]),
            )
        )

    def _accounting_period(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
        period = request["initial_period"]
        assert isinstance(period, Mapping)
        return SqlAlchemyEosAccountingPeriodRepository(
            self._session_factory
        ).create_open_period(
            AccountingPeriodInput(
                tenant_id=str(request["tenant_id"]),
                company_id=str(request["company_id"]),
                period_id=str(period["period_id"]),
                fiscal_year=int(period["fiscal_year"]),
                period_no=int(period["period_no"]),
                start_date=period["start_date"],
                end_date=period["end_date"],
            )
        )

    def _fx_policy(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
        source = self._profile.source_admissions["fx"]
        assert isinstance(source, Mapping)
        relative = source["policy_reference"]
        assert isinstance(relative, str)
        policy = json.loads((self._repository_root / relative).read_text(encoding="utf-8"))
        defaults = policy["eos_policy_defaults"]
        pair = policy["phase1_supported_pairs"][0]
        policy_id = _stable_id(
            "fx-policy",
            str(request["tenant_id"]),
            str(request["company_id"]),
            str(source["profile_id"]),
        )
        semantics = {
            "tenant_id": request["tenant_id"],
            "company_id": request["company_id"],
            "policy_id": policy_id,
            "version": int(source["profile_version"]),
            "purpose": defaults["purpose"],
            "base_currency": pair["base_currency"],
            "quote_currency": pair["quote_currency"],
            "rate_kind": defaults["rate_kind"],
            "source_provider_id": policy["source"]["provider_id"],
            "publication_selector": defaults["publication_selector"],
            "effective_from": request["effective_from"].isoformat(),
            "effective_to": None,
            "allow_previous_business_day": defaults["allow_previous_business_day"],
            "max_staleness_business_days": defaults["max_staleness_business_days"],
            "rounding_mode": defaults["rounding_mode"],
            "rate_decimal_scale": defaults["rate_decimal_scale"],
            "approved_by": request["finance_authority_subject_id"],
            "approval_proof_hash": request["approval_proof_hash"],
        }
        policy_hash = fx_policy_hash(semantics)
        return SqlAlchemyEosFxRateRepository(
            self._session_factory
        ).create_approved_policy(
            FxRatePolicyInput(
                tenant_id=str(request["tenant_id"]),
                company_id=str(request["company_id"]),
                policy_id=policy_id,
                version=int(source["profile_version"]),
                purpose=str(defaults["purpose"]),
                base_currency=str(pair["base_currency"]),
                quote_currency=str(pair["quote_currency"]),
                rate_kind=str(defaults["rate_kind"]),
                source_provider_id=str(policy["source"]["provider_id"]),
                publication_selector=str(defaults["publication_selector"]),
                effective_from=request["effective_from"],
                allow_previous_business_day=bool(
                    defaults["allow_previous_business_day"]
                ),
                max_staleness_business_days=int(
                    defaults["max_staleness_business_days"]
                ),
                rounding_mode=str(defaults["rounding_mode"]),
                rate_decimal_scale=int(defaults["rate_decimal_scale"]),
                approved_by=str(request["finance_authority_subject_id"]),
                approval_proof_hash=str(request["approval_proof_hash"]),
                policy_hash=policy_hash,
            )
        )

    def _d12_admission(self) -> Mapping[str, Any]:
        source = self._profile.source_admissions["d12"]
        assert isinstance(source, Mapping)
        return {
            "catalog_id": source["catalog_id"],
            "catalog_version": source["catalog_version"],
            "catalog_digest": source["catalog_digest"],
            "template_id": source["template_id"],
            "template_version": source["template_version"],
            "template_digest": source["template_digest"],
            "activation_state": "ADMITTED_PENDING_ACTIVE_PROJECT",
        }

    def _approval_policy_boundary(self) -> Mapping[str, Any]:
        boundary = self._profile.value["approval_policy_boundary"]
        assert isinstance(boundary, Mapping)
        return {
            **dict(boundary),
            "state": "TENANT_CONFIGURATION_REQUIRED",
            "business_ready_claimed": False,
        }


def _provision_request(
    *,
    tenant_id: str,
    requester_subject_id: str,
    payload: Mapping[str, Any],
    profile: TenantBusinessFoundationProfile,
) -> dict[str, Any]:
    fields = {
        "foundation_id",
        "company_id",
        "company_code",
        "company_name",
        "functional_currency",
        "presentation_currency",
        "business_timezone",
        "tenant_code",
        "entity_code",
        "effective_from",
        "initial_period",
        "finance_authority_subject_id",
        "approval_proof_hash",
        "profile_id",
        "profile_digest",
    }
    if set(payload) != fields:
        raise _invalid("payload", "fields do not match the foundation contract")
    if payload.get("profile_id") != profile.profile_id or payload.get(
        "profile_digest"
    ) != profile.profile_digest:
        raise _conflict("requested foundation profile is not the admitted profile")
    functional = _currency("functional_currency", payload.get("functional_currency"))
    presentation = _currency(
        "presentation_currency", payload.get("presentation_currency")
    )
    if functional not in profile.supported_currencies or presentation not in profile.supported_currencies:
        raise _invalid("currency", "is not admitted by the product profile")
    period = payload.get("initial_period")
    if not isinstance(period, Mapping) or set(period) != {
        "period_id",
        "fiscal_year",
        "period_no",
        "start_date",
        "end_date",
    }:
        raise _invalid("initial_period", "fields do not match the period contract")
    normalized_period = {
        "period_id": _uuid("initial_period.period_id", period.get("period_id")),
        "fiscal_year": _positive_int("initial_period.fiscal_year", period.get("fiscal_year")),
        "period_no": _positive_int("initial_period.period_no", period.get("period_no")),
        "start_date": _date("initial_period.start_date", period.get("start_date")),
        "end_date": _date("initial_period.end_date", period.get("end_date")),
    }
    if normalized_period["end_date"] < normalized_period["start_date"]:
        raise _invalid("initial_period", "end_date precedes start_date")
    approval_proof_hash = str(payload.get("approval_proof_hash") or "")
    try:
        validate_hash_ref(approval_proof_hash)
    except ValueError as exc:
        raise _invalid("approval_proof_hash", "must be a sha256 hash reference") from exc
    request = {
        "tenant_id": _scoped_id("tenant_id", tenant_id),
        "requester_subject_id": _scoped_id(
            "requester_subject_id", requester_subject_id
        ),
        "foundation_id": _uuid("foundation_id", payload.get("foundation_id")),
        "company_id": _uuid("company_id", payload.get("company_id")),
        "company_code": _code("company_code", payload.get("company_code")),
        "company_name": _text("company_name", payload.get("company_name"), 256),
        "functional_currency": functional,
        "presentation_currency": presentation,
        "business_timezone": _text(
            "business_timezone", payload.get("business_timezone"), 64
        ),
        "tenant_code": _tenant_code(payload.get("tenant_code")),
        "entity_code": _four_character_code(
            "entity_code", payload.get("entity_code")
        ),
        "effective_from": _date("effective_from", payload.get("effective_from")),
        "initial_period": normalized_period,
        "finance_authority_subject_id": _scoped_id(
            "finance_authority_subject_id",
            payload.get("finance_authority_subject_id"),
        ),
        "approval_proof_hash": approval_proof_hash,
        "profile_id": profile.profile_id,
        "profile_digest": profile.profile_digest,
    }
    if request["business_timezone"] != profile.value["legal_entity_defaults"]["business_timezone"]:
        raise _invalid("business_timezone", "differs from admitted profile")
    request["request_hash"] = semantic_sha256_hash_ref(_wire(request))
    return request


def _stable_id(*parts: str) -> str:
    return str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            "https://nex-platform.local/eos/tenant-foundation/" + "/".join(parts),
        )
    )


def _wire(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _wire(item) for key, item in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return [_wire(item) for item in value]
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _uuid(field: str, value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise _invalid(field, "must be a UUID") from exc


def _scoped_id(field: str, value: object) -> str:
    text = str(value or "").strip()
    if _SCOPED_ID.fullmatch(text) is None:
        raise _invalid(field, "has invalid shape")
    return text


def _code(field: str, value: object) -> str:
    text = str(value or "").strip()
    if _CODE.fullmatch(text) is None:
        raise _invalid(field, "has invalid shape")
    return text


def _tenant_code(value: object) -> str:
    return _four_character_code("tenant_code", value)


def _four_character_code(field: str, value: object) -> str:
    text = str(value or "").strip().upper()
    if len(text) != 4 or not text.isalnum():
        raise _invalid(field, "must be four alphanumeric characters")
    return text


def _currency(field: str, value: object) -> str:
    text = str(value or "").strip().upper()
    if _CURRENCY.fullmatch(text) is None:
        raise _invalid(field, "must be a three-letter currency code")
    return text


def _date(field: str, value: object) -> date:
    try:
        return value if isinstance(value, date) else date.fromisoformat(str(value))
    except ValueError as exc:
        raise _invalid(field, "must be an ISO date") from exc


def _positive_int(field: str, value: object) -> int:
    if isinstance(value, bool):
        raise _invalid(field, "must be a positive integer")
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(field, "must be a positive integer") from exc
    if result < 1:
        raise _invalid(field, "must be a positive integer")
    return result


def _text(field: str, value: object, limit: int) -> str:
    text = str(value or "").strip()
    if not text or len(text) > limit:
        raise _invalid(field, f"must contain 1..{limit} characters")
    return text


def _invalid(field: str, detail: str) -> TenantBusinessFoundationError:
    return TenantBusinessFoundationError(
        "EOS_FOUNDATION_INPUT_INVALID",
        f"{field} {detail}",
        status_code=400,
    )


def _conflict(detail: str) -> TenantBusinessFoundationError:
    return TenantBusinessFoundationError(
        "EOS_FOUNDATION_SEMANTIC_CONFLICT", detail, status_code=409
    )


def _unavailable() -> TenantBusinessFoundationError:
    return TenantBusinessFoundationError(
        "EOS_FOUNDATION_PERSISTENCE_UNAVAILABLE",
        "Tenant business foundation persistence is unavailable",
        status_code=503,
        retryable=True,
    )


__all__ = [
    "EOS_TENANT_BUSINESS_FOUNDATION_TABLE",
    "EOS_TENANT_FOUNDATION_STEP_TABLE",
    "FOUNDATION_STEPS",
    "TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE",
    "TENANT_BUSINESS_FOUNDATION_READ_SCOPE",
    "EosTenantBusinessFoundationCoordinator",
    "SqlAlchemyTenantBusinessFoundationRepository",
    "TenantBusinessFoundationError",
]
