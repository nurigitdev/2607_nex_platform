"""Strict HR owner consumer and current-EOS-authority selector composition."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
from nex_runtime.hr_leave_basis_contracts import (
    LEAVE_BASIS_PATH,
    HrLeaveBasisQuery,
    HrLeaveBasisResult,
)
from nex_runtime.hr_leave_cancellation_contracts import (
    CANCELLATION_SCOPE,
    HrLeaveCancellationRequest,
)

from .authorization import AuthorizationSubjectDenied
from .employee_directory import SqlAlchemyEosEmployeeDirectoryRepository
from .hr_approval_effects import EosHrEffectSource
from .legal_entities import SqlAlchemyEosLegalEntityRepository
from .organization import SqlAlchemyEosOrganizationRepository
from .organization_historical_authorization import (
    normalize_effective_authorization_revision,
)


class EosHrLeaveBasisError(ValueError):
    def __init__(self, code, detail, status_code=409):
        super().__init__(detail)
        self.error_code, self.detail, self.status_code = code, detail, status_code
        self.retryable = status_code >= 500


@dataclass(frozen=True)
class HttpHrLeaveCancellationBasisClient:
    base_url: str
    service_token: str = field(repr=False)
    timeout_seconds: float = 5.0
    transport: object = field(default=None, repr=False)
    clock: object = field(default=lambda: datetime.now(UTC), repr=False)

    def __post_init__(self):
        address = urlsplit(self.base_url)
        if (
            not address.hostname
            or address.username is not None
            or address.password is not None
            or address.path not in {"", "/"}
            or address.query
            or address.fragment
            or address.scheme
            not in ({"http", "https"} if self.transport is not None else {"https"})
            or not isinstance(self.service_token, str)
            or not self.service_token.strip()
            or self.service_token != self.service_token.strip()
            or isinstance(self.timeout_seconds, bool)
            or not 0 < self.timeout_seconds <= 10
        ):
            raise ValueError(
                "Explicit secure HR endpoint, service token and bounded timeout are required"
            )

    def resolve(self, query):
        query = HrLeaveBasisQuery.model_validate(query)
        try:
            with (
                httpx.Client(
                    transport=self.transport,
                    timeout=self.timeout_seconds,
                    follow_redirects=False,
                ) as client,
                client.stream(
                    "POST",
                    self.base_url.rstrip("/") + LEAVE_BASIS_PATH,
                    json=query.model_dump(mode="json"),
                    headers={
                        "Authorization": "Bearer " + self.service_token,
                        "Cache-Control": "no-store",
                    },
                ) as response,
            ):
                if response.status_code != 200:
                    status = (
                        response.status_code
                        if response.status_code in {403, 404, 409, 422, 503}
                        else 502
                    )
                    raise EosHrLeaveBasisError(
                        "EOS_HR_LEAVE_BASIS_DENIED",
                        "HR owner read denied or unavailable",
                        status,
                    )
                if not response.headers.get("content-type", "").startswith(
                    "application/json"
                ):
                    raise ValueError("HR response must be JSON")
                chunks, length = [], 0
                for chunk in response.iter_bytes():
                    length += len(chunk)
                    if length > 4 * 1024 * 1024:
                        raise ValueError("HR response exceeds the bounded original set")
                    chunks.append(chunk)
            result = HrLeaveBasisResult.model_validate_json(b"".join(chunks))
            now = self.clock()
            if (
                result.query != query
                or now.tzinfo is None
                or not result.checked_at <= now < result.expires_at
            ):
                raise ValueError("HR response scope or observation freshness differs")
            return result
        except httpx.HTTPError as exc:
            raise EosHrLeaveBasisError(
                "EOS_HR_LEAVE_BASIS_UNAVAILABLE", "HR owner read is unavailable", 503
            ) from exc
        except (ValueError, TypeError, AttributeError) as exc:
            if isinstance(exc, EosHrLeaveBasisError):
                raise
            raise EosHrLeaveBasisError(
                "EOS_HR_LEAVE_BASIS_INVALID", "HR owner read response is invalid", 502
            ) from exc


class EosHrCancellationBasisResolver:
    def __init__(
        self,
        sessions,
        authorization,
        source,
        client,
        *,
        clock=lambda: datetime.now(UTC),
    ):
        self._sessions, self._authorization, self._source, self._client = (
            sessions,
            authorization,
            source,
            client,
        )
        self._clock = clock

    def resolve(self, *, tenant_id, actor_subject_id, request):
        command = HrLeaveCancellationRequest.model_validate(request)
        self._authorize(tenant_id, actor_subject_id)
        profile = SqlAlchemyEosEmployeeDirectoryRepository(self._sessions).get_profile(
            tenant_id=tenant_id,
            subject_id=actor_subject_id,
        )
        if profile is None or profile["status"] != "ACTIVE":
            raise EosHrLeaveBasisError(
                "EOS_HR_LEAVE_BASIS_EMPLOYEE_DENIED",
                "Current active employee is required",
                403,
            )
        context = SqlAlchemyEosOrganizationRepository(
            self._sessions
        ).resolve_subject_company_context(
            tenant_id=tenant_id,
            subject_id=actor_subject_id,
            effective_at=self._clock(),
        )
        company = SqlAlchemyEosLegalEntityRepository(self._sessions).get_legal_entity(
            tenant_id=tenant_id,
            company_id=context["company_id"],
        )
        if company is None or company["status"] != "ACTIVE":
            raise EosHrLeaveBasisError(
                "EOS_HR_LEAVE_BASIS_COMPANY_DENIED",
                "Current active company is required",
                403,
            )
        originals = [
            self._source.get(
                tenant_id=tenant_id, effect_id=item.original_effect_id
            ).authority
            for item in command.targets
        ]
        if (
            any(
                original.canonical_operation_id != "HR.LEAVE.REQUEST"
                or (original.tenant_id, str(original.company_id), original.employee_ref)
                != (tenant_id, context["company_id"], actor_subject_id)
                or str(original.document_id) != str(command.original_document_id)
                or original.document_revision != command.original_document_revision
                or original.document_content_hash
                != command.original_document_content_hash
                for original in originals
            )
            or len({original.effect.leave_class for original in originals}) != 1
        ):
            raise EosHrLeaveBasisError(
                "EOS_HR_LEAVE_BASIS_ORIGINAL_DENIED",
                "Original leave is outside current owner scope",
                403,
            )
        query = HrLeaveBasisQuery(
            tenant_id=tenant_id,
            company_id=context["company_id"],
            employee_ref=actor_subject_id,
            original_document_id=command.original_document_id,
            original_document_revision=command.original_document_revision,
            original_document_content_hash=command.original_document_content_hash,
            leave_class=originals[0].effect.leave_class,
            business_timezone=company["business_timezone"],
            targets=[
                {
                    "effect_id": original.effect_id,
                    "effect_semantic_hash": original.effect_semantic_hash,
                }
                for original in originals
            ],
        )
        result = self._client.resolve(query)
        self._authorize(tenant_id, actor_subject_id)
        return result

    def _authorize(self, tenant, actor):
        try:
            value = self._authorization.effective_authorization(
                tenant_id=tenant, subject_id=actor
            )
        except AuthorizationSubjectDenied as exc:
            raise EosHrLeaveBasisError(
                "EOS_HR_LEAVE_BASIS_SUBJECT_DENIED", "OA denied current subject", 403
            ) from exc
        except Exception as exc:
            raise EosHrLeaveBasisError(
                "EOS_HR_LEAVE_BASIS_AUTHORIZATION_UNAVAILABLE",
                "OA current authority is unavailable",
                503,
            ) from exc
        if (
            not isinstance(value, dict)
            or value.get("tenant_id") != tenant
            or value.get("subject_id") != actor
            or value.get("active") is not True
            or not isinstance(value.get("scopes"), (list, tuple, set, frozenset))
            or CANCELLATION_SCOPE not in value["scopes"]
        ):
            raise EosHrLeaveBasisError(
                "EOS_HR_LEAVE_BASIS_ACTION_DENIED",
                "Current explicit leave cancellation action is required",
                403,
            )
        try:
            revision = normalize_effective_authorization_revision(value.get("revision_hash"))
        except ValueError as exc:
            raise EosHrLeaveBasisError(
                "EOS_HR_LEAVE_BASIS_AUTHORIZATION_INVALID",
                "Current OA revision is invalid",
                503,
            ) from exc
        return revision


def build_hr_leave_basis_client(environ):
    address = environ.get("NEX_HR_BASE_URL", "")
    token = environ.get("NEX_EOS_TO_HR_SERVICE_TOKEN", "")
    return (
        HttpHrLeaveCancellationBasisClient(address, token)
        if address and token
        else None
    )


def build_hr_leave_basis_resolver(sessions, authorization, environ):
    if sessions is None or authorization is None:
        return None
    client = build_hr_leave_basis_client(environ)
    return (
        EosHrCancellationBasisResolver(
            sessions, authorization, EosHrEffectSource(sessions), client
        )
        if client is not None
        else None
    )
