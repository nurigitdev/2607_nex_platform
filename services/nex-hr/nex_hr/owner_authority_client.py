from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
from nex_runtime.hr_authority_contracts import (
    HrAttendanceContext,
    HrRosterAuthority,
    HrRosterQuery,
    HrWorkforceQuery,
    hr_authority_query_hash,
)
from nex_runtime.hr_effect_contracts import HrEffectSource
from nex_runtime.hr_historical_authority_contracts import (
    HrHistoricalRosterAuthority,
    validate_hr_roster_receipt,
)
from pydantic import ValidationError


class HrOwnerAuthorityError(RuntimeError):
    def __init__(self, code: str, detail: str, status_code: int):
        self.code = code
        self.status_code = status_code
        super().__init__(detail)


@dataclass(frozen=True)
class HttpEosHrAuthorityClient:
    base_url: str
    service_token: str = field(repr=False)
    timeout_seconds: float = 10.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )
    clock: Callable[[], datetime] = field(
        default=lambda: datetime.now(UTC), repr=False, compare=False
    )

    def resolve_effect(self, delivery):
        if not self.service_token.strip():
            raise HrOwnerAuthorityError(
                "HR_OWNER_TRUST_UNAVAILABLE", "EOS service trust is unavailable", 503
            )
        try:
            with httpx.Client(
                transport=self.transport,
                timeout=self.timeout_seconds,
                follow_redirects=False,
            ) as client:
                response = client.get(
                    self.base_url.rstrip("/")
                    + f"/internal/v1/hr/approval-effects/{delivery.event_payload.effect_id}",
                    headers={
                        "Authorization": f"Bearer {self.service_token}",
                        "X-NeX-Tenant-Id": delivery.tenant_id,
                        "Cache-Control": "no-store",
                    },
                )
            if response.status_code != 200:
                raise HrOwnerAuthorityError(
                    "HR_EFFECT_OWNER_DENIED",
                    "EOS effect source is unavailable",
                    response.status_code
                    if response.status_code in {403, 404, 409, 503}
                    else 502,
                )
            source = HrEffectSource.model_validate(response.json())
            if source.delivery != delivery:
                raise HrOwnerAuthorityError(
                    "HR_EFFECT_SOURCE_MISMATCH", "EOS effect source differs", 409
                )
            return source
        except httpx.HTTPError as exc:
            raise HrOwnerAuthorityError(
                "HR_EFFECT_OWNER_UNAVAILABLE", "EOS effect source is unavailable", 503
            ) from exc
        except ValueError as exc:
            raise HrOwnerAuthorityError(
                "HR_EFFECT_SOURCE_INVALID", "EOS effect source is invalid", 502
            ) from exc

    def resolve_workforce(
        self,
        *,
        tenant_id: str,
        actor_subject_id: str,
        query: HrWorkforceQuery,
        require_complete: bool = True,
    ) -> HrRosterAuthority:
        result = self._request(
            "/internal/v1/hr/workforce:resolve",
            tenant_id,
            actor_subject_id,
            query.model_dump(mode="json"),
            query.roster_query(),
            "eos.hr-workforce-authority.v1",
        )
        if len(result.items) != 1 or result.items[0].employee_ref != query.employee_ref:
            raise HrOwnerAuthorityError(
                "HR_WORKFORCE_RESPONSE_INVALID", "Workforce identity is not bound", 502
            )
        self._require_complete(result, require_complete)
        return result

    def resolve_context(self, *, tenant_id, actor_subject_id, query):
        response = self._post("/internal/v1/hr/attendance-context:resolve", tenant_id, actor_subject_id, query.model_dump(mode="json"))
        try:
            value = HrAttendanceContext.model_validate(response.json())
            ZoneInfo(value.business_timezone)
            now = self.clock().astimezone(UTC)
            auth = value.authorization
            if (value.tenant_id != tenant_id or value.actor_subject_id != actor_subject_id
                or value.scope_kind != query.scope_kind or value.action != query.action
                or auth.checked_at > now + timedelta(seconds=5) or auth.expires_at <= now
                or auth.expires_at - auth.checked_at > timedelta(seconds=60)):
                raise ValueError("Context is not fresh and actor-bound")
            return value
        except (ValueError, KeyError) as exc:
            raise HrOwnerAuthorityError("HR_OWNER_CONTEXT_INVALID", "EOS context is malformed or mismatched", 502) from exc

    def resolve_roster(
        self,
        *,
        tenant_id: str,
        actor_subject_id: str,
        query: HrRosterQuery,
        require_complete: bool = True,
    ) -> tuple[HrRosterAuthority, ...]:
        if query.page != 1 or query.source_hash is not None:
            raise HrOwnerAuthorityError(
                "HR_ROSTER_START_INVALID",
                "Collection must start from the first source page",
                422,
            )
        pages = []
        subjects = set()
        current = query.model_copy(
            update={"observation_time": query.observation_time or self.clock()}
        )
        while True:
            result = self._request(
                "/internal/v1/hr/attendance-roster:resolve",
                tenant_id,
                actor_subject_id,
                current.model_dump(mode="json"),
                current,
                "eos.hr-roster-authority.v1",
            )
            if result.total_count > 500:
                raise HrOwnerAuthorityError(
                    "HR_ROSTER_LIMIT_EXCEEDED", "Narrow the workforce selector", 409
                )
            if pages and (
                result.schema_version != pages[0].schema_version
                or result.source_hash != pages[0].source_hash
                or result.authorization.revision_hash
                != pages[0].authorization.revision_hash
                or result.total_count != pages[0].total_count
                or result.business_timezone != pages[0].business_timezone
                or result.observed_until != pages[0].observed_until
                or result.history_complete != pages[0].history_complete
            ):
                raise HrOwnerAuthorityError(
                    "HR_ROSTER_SOURCE_CHANGED",
                    "Authority changed during collection",
                    409,
                )
            for item in result.items:
                if item.employee_ref in subjects:
                    raise HrOwnerAuthorityError(
                        "HR_ROSTER_RESPONSE_INVALID", "Duplicate roster identity", 502
                    )
                subjects.add(item.employee_ref)
            self._require_complete(result, require_complete)
            pages.append(result)
            if not result.has_next:
                return tuple(pages)
            current = current.model_copy(
                update={"page": current.page + 1, "source_hash": result.source_hash}
            )

    def _post(self, path, tenant, actor, payload):
        if not self.service_token.strip():
            raise HrOwnerAuthorityError(
                "HR_OWNER_TRUST_UNAVAILABLE", "EOS service trust is unavailable", 503
            )
        try:
            with httpx.Client(
                transport=self.transport,
                timeout=self.timeout_seconds,
                follow_redirects=False,
            ) as client:
                response = client.post(
                    self.base_url.rstrip("/") + path,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {self.service_token}",
                        "X-NeX-Tenant-Id": tenant,
                        "X-NeX-Subject-Id": actor,
                        "Accept": "application/json",
                        "Cache-Control": "no-store",
                    },
                )
        except httpx.HTTPError as exc:
            raise HrOwnerAuthorityError(
                "HR_OWNER_UNAVAILABLE", "EOS authority is unavailable", 503
            ) from exc
        if response.status_code != 200:
            status = (
                response.status_code
                if response.status_code in {403, 404, 409, 422, 503}
                else 502
            )
            raise HrOwnerAuthorityError(
                "HR_OWNER_REQUEST_DENIED" if status < 500 else "HR_OWNER_UNAVAILABLE",
                "EOS authority request was denied or unavailable",
                status,
            )
        return response

    def _request(self, path, tenant, actor, payload, query, schema):
        response = self._post(path, tenant, actor, payload)
        try:
            value = validate_hr_roster_receipt(response.json())
        except (ValueError, ValidationError) as exc:
            raise HrOwnerAuthorityError(
                "HR_OWNER_RESPONSE_INVALID", "EOS authority response is malformed", 502
            ) from exc
        now = self.clock().astimezone(UTC)
        expected_size = min(
            query.page_size,
            max(0, value.total_count - (query.page - 1) * query.page_size),
        )
        zone = ZoneInfo(value.business_timezone)
        start = datetime.combine(query.period_start, time.min, zone).astimezone(UTC)
        end = datetime.combine(
            query.period_end + timedelta(days=1), time.min, zone
        ).astimezone(UTC)
        observation_end = min(end, query.observation_time or now)
        if (
            value.schema_version not in (schema, schema.replace(".v1", ".v2"))
            or value.tenant_id != tenant
            or value.actor_subject_id != actor
            or value.company_id != query.company_id
            or value.scope_kind != query.scope_kind
            or value.action != query.action
            or value.period_start != query.period_start
            or value.period_end != query.period_end
            or value.query_hash != hr_authority_query_hash(tenant, actor, query)
            or value.observed_until > now + timedelta(seconds=5)
            or (
                query.observation_time is not None
                and value.observed_until != observation_end
            )
            or value.observed_until <= start
            or value.observed_until > end
            or value.period_complete != (value.observed_until == end)
            or value.authorization.checked_at > now + timedelta(seconds=5)
            or value.authorization.expires_at <= now
            or value.authorization.expires_at - value.authorization.checked_at
            > timedelta(seconds=60)
            or value.page != query.page
            or value.page_size != query.page_size
            or len(value.items) != expected_size
            or value.has_next != (query.page * query.page_size < value.total_count)
            or (
                query.source_hash is not None and value.source_hash != query.source_hash
            )
            or (
                query.scope_kind == "SELF"
                and any(item.employee_ref != actor for item in value.items)
            )
            or (
                query.employee_ref is not None
                and any(item.employee_ref != query.employee_ref for item in value.items)
            )
            or any(
                interval.interval_start < start
                or interval.interval_end > value.observed_until
                for item in value.items
                for interval in item.intervals
            )
        ):
            raise HrOwnerAuthorityError(
                "HR_OWNER_RESPONSE_MISMATCH",
                "EOS authority response is not query-bound and fresh",
                502,
            )
        if isinstance(value, HrHistoricalRosterAuthority) and (
            value.coverage.interval_start != start
            or any(
                proof.admitted_at > now + timedelta(seconds=5)
                for proof in value.source_admissions
            )
        ):
            raise HrOwnerAuthorityError(
                "HR_OWNER_RESPONSE_MISMATCH",
                "Historical authority coverage is not query-bound",
                502,
            )
        return value

    @staticmethod
    def _require_complete(value, required):
        if required and (
            not value.history_complete or not value.period_complete or not value.items
        ):
            raise HrOwnerAuthorityError(
                "HR_AUTHORITY_INCOMPLETE",
                "Complete historical authority is required",
                409,
            )


def build_hr_owner_authority_client(
    environ: Mapping[str, str],
) -> HttpEosHrAuthorityClient | None:
    token = environ.get("NEX_HR_TO_EOS_SERVICE_TOKEN", "")
    if not token.strip():
        return None
    return HttpEosHrAuthorityClient(
        base_url=environ.get("NEX_EOS_BASE_URL", "http://127.0.0.1:8107"),
        service_token=token,
    )
