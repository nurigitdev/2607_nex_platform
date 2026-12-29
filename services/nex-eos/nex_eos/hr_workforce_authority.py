from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from nex_runtime.hr_authority_contracts import (
    HrAttendanceContext,
    HrAttendanceContextQuery,
    HrRosterAuthority,
    HrRosterQuery,
    HrWorkforceQuery,
    hr_authority_query_hash,
)
from nex_runtime.hr_historical_authority_contracts import HrHistoricalRosterAuthority
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .authorization import AuthorizationSource, AuthorizationSubjectDenied
from .employee_directory import (
    EosEmployeeDirectoryError,
    SqlAlchemyEosEmployeeDirectoryRepository,
)
from .hr_governed_history import (
    GovernedWorkforceHistory,
    HistoricalWorkforceError,
    native_root_covers_interval,
)
from .legal_entities import EosLegalEntityError, SqlAlchemyEosLegalEntityRepository
from .organization import EosOrganizationError, SqlAlchemyEosOrganizationRepository
from .organization_historical_authorization import (
    EosOrganizationObservationAuthorizationError,
    EosOrganizationObservationAuthorizationService,
    normalize_effective_authorization_revision,
)
from .organization_history import (
    EosOrganizationHistoryError,
    SqlAlchemyEosOrganizationHistoryRepository,
)

MAX_INTERVALS = 5000
MAX_EMPLOYEES = 500


class HrWorkforceAuthorityError(RuntimeError):
    def __init__(self, code: str, detail: str, status_code: int = 409):
        self.code = code
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


class EosHrWorkforceAuthorityService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        authorization: AuthorizationSource,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._sessions = sessions
        self._authorization = authorization
        self._clock = clock

    def resolve_context(self, *, tenant_id: str, actor_subject_id: str, query: HrAttendanceContextQuery):
        now = self._clock()
        revision = self._authorize(tenant_id, actor_subject_id, query.action)
        try:
            profile = SqlAlchemyEosEmployeeDirectoryRepository(self._sessions).get_profile(
                tenant_id=tenant_id, subject_id=actor_subject_id,
            )
            if profile is None or profile["status"] != "ACTIVE":
                raise HrWorkforceAuthorityError("HR_ACTOR_PROFILE_DENIED", "Active employee identity is required", 403)
            context = SqlAlchemyEosOrganizationRepository(self._sessions).resolve_subject_company_context(
                tenant_id=tenant_id, subject_id=actor_subject_id, effective_at=now,
            )
            company = SqlAlchemyEosLegalEntityRepository(self._sessions).get_legal_entity(
                tenant_id=tenant_id, company_id=context["company_id"],
            )
            if company is None:
                raise HrWorkforceAuthorityError("HR_COMPANY_UNPROVEN", "Company mapping is unavailable", 409)
            return HrAttendanceContext(
                schema_version="eos.hr-attendance-context.v1", tenant_id=tenant_id,
                actor_subject_id=actor_subject_id, scope_kind=query.scope_kind, action=query.action,
                company_id=context["company_id"], company_code=company["company_code"],
                company_name=company["name"], business_timezone=company["business_timezone"],
                employee_id=profile["employee_id"], display_name=profile["display_name"],
                authorization={"revision_hash": revision, "checked_at": now,
                               "expires_at": now + timedelta(seconds=60),
                               "company_authority_hash": context["authority_hash"]},
            ).model_dump(mode="json")
        except (EosOrganizationError, EosEmployeeDirectoryError, EosLegalEntityError) as exc:
            raise HrWorkforceAuthorityError(exc.error_code, exc.detail, exc.status_code) from exc
        except (SQLAlchemyError, ValidationError) as exc:
            raise HrWorkforceAuthorityError("HR_WORKFORCE_SOURCE_UNAVAILABLE", "Workforce authority is unavailable", 503) from exc

    def resolve_workforce(
        self, *, tenant_id: str, actor_subject_id: str, query: HrWorkforceQuery
    ) -> dict[str, Any]:
        result = self.resolve_roster(
            tenant_id=tenant_id,
            actor_subject_id=actor_subject_id,
            query=query.roster_query(),
        )
        version = (
            "v2" if result["schema_version"] == "eos.hr-roster-authority.v2" else "v1"
        )
        return {**result, "schema_version": "eos.hr-workforce-authority." + version}

    def resolve_roster(
        self, *, tenant_id: str, actor_subject_id: str, query: HrRosterQuery
    ) -> dict[str, Any]:
        now = self._clock()
        if not isinstance(now, datetime) or now.tzinfo is None:
            raise HrWorkforceAuthorityError(
                "HR_AUTHORIZATION_CLOCK_INVALID",
                "Aware authorization clock is required",
                503,
            )
        now = now.astimezone(UTC)
        revision = self._authorize(tenant_id, actor_subject_id, query.action)
        if query.scope_kind == "SELF" and query.employee_ref not in (
            None,
            actor_subject_id,
        ):
            raise HrWorkforceAuthorityError(
                "HR_SELF_SUBJECT_MISMATCH",
                "Self scope cannot select another employee",
                403,
            )
        try:
            with self._sessions() as session:
                # All existing owner repositories share one read-only snapshot.
                options = (
                    {"isolation_level": "REPEATABLE READ", "postgresql_readonly": True}
                    if session.get_bind().dialect.name == "postgresql"
                    else {}
                )
                connection = session.connection(execution_options=options)
                scoped = sessionmaker(
                    bind=connection, join_transaction_mode="rollback_only"
                )
                return self._resolve(
                    scoped, tenant_id, actor_subject_id, query, revision, now
                )
        except HrWorkforceAuthorityError:
            raise
        except HistoricalWorkforceError as exc:
            raise HrWorkforceAuthorityError(
                exc.code, exc.detail, exc.status_code
            ) from exc
        except (
            EosOrganizationError,
            EosOrganizationHistoryError,
            EosOrganizationObservationAuthorizationError,
            EosEmployeeDirectoryError,
            EosLegalEntityError,
        ) as exc:
            raise HrWorkforceAuthorityError(
                exc.error_code, exc.detail, exc.status_code
            ) from exc
        except (SQLAlchemyError, ValidationError) as exc:
            raise HrWorkforceAuthorityError(
                "HR_WORKFORCE_SOURCE_UNAVAILABLE",
                "Workforce authority is unavailable",
                503,
            ) from exc

    def _authorize(self, tenant: str, actor: str, action: str) -> str:
        try:
            value = self._authorization.effective_authorization(
                tenant_id=tenant, subject_id=actor
            )
        except AuthorizationSubjectDenied as exc:
            raise HrWorkforceAuthorityError(
                "HR_SUBJECT_DENIED", "OA denied current subject authority", 403
            ) from exc
        except Exception as exc:
            raise HrWorkforceAuthorityError(
                "HR_AUTHORIZATION_UNAVAILABLE",
                "OA current authorization is unavailable",
                503,
            ) from exc
        if not isinstance(value, Mapping):
            raise HrWorkforceAuthorityError(
                "HR_AUTHORIZATION_INVALID", "OA authority response is malformed", 503
            )
        if (
            value.get("tenant_id") != tenant
            or value.get("subject_id") != actor
            or value.get("active") is not True
            or not isinstance(value.get("scopes"), (tuple, list, set, frozenset))
            or action not in value["scopes"]
        ):
            raise HrWorkforceAuthorityError(
                "HR_CURRENT_SCOPE_DENIED", "Current HR action is not authorized", 403
            )
        try:
            return normalize_effective_authorization_revision(
                value.get("revision_hash")
            )
        except ValueError as exc:
            raise HrWorkforceAuthorityError(
                "HR_AUTHORIZATION_INVALID", "OA authority revision is invalid", 503
            ) from exc

    def _resolve(
        self,
        sessions: sessionmaker[Session],
        tenant: str,
        actor: str,
        query: HrRosterQuery,
        revision: str,
        now: datetime,
    ) -> dict[str, Any]:
        organization = SqlAlchemyEosOrganizationRepository(sessions)
        history = SqlAlchemyEosOrganizationHistoryRepository(sessions)
        employees = SqlAlchemyEosEmployeeDirectoryRepository(sessions)
        actor_profile = employees.get_profile(tenant_id=tenant, subject_id=actor)
        if actor_profile is None or actor_profile["status"] != "ACTIVE":
            raise HrWorkforceAuthorityError(
                "HR_ACTOR_PROFILE_DENIED", "Active employee identity is required", 403
            )
        company_context = organization.resolve_subject_company_context(
            tenant_id=tenant, subject_id=actor, effective_at=now
        )
        if company_context["company_id"] != str(query.company_id):
            raise HrWorkforceAuthorityError(
                "HR_COMPANY_SCOPE_DENIED",
                "Company is outside current employee authority",
                403,
            )
        company = SqlAlchemyEosLegalEntityRepository(sessions).get_legal_entity(
            tenant_id=tenant, company_id=str(query.company_id)
        )
        if company is None:
            raise HrWorkforceAuthorityError(
                "HR_COMPANY_UNPROVEN", "Company mapping is unavailable", 409
            )
        root = company_context["organization_lineage"][-1]["org_unit_id"]
        zone = ZoneInfo(company["business_timezone"])
        start = datetime.combine(query.period_start, time.min, zone).astimezone(UTC)
        if start >= now:
            raise HrWorkforceAuthorityError(
                "HR_PERIOD_IN_FUTURE", "Future workforce authority is not proven", 422
            )
        end = datetime.combine(
            query.period_end + timedelta(days=1), time.min, zone
        ).astimezone(UTC)
        if query.observation_time is not None and query.observation_time > now:
            raise HrWorkforceAuthorityError(
                "HR_OBSERVATION_TIME_INVALID", "Future observation is not proven", 422
            )
        observation_end = min(end, query.observation_time or now).astimezone(UTC)
        if observation_end <= start:
            raise HrWorkforceAuthorityError(
                "HR_OBSERVATION_TIME_INVALID",
                "Observation must be past and inside the period",
                422,
            )
        joined = GovernedWorkforceHistory(
            sessions,
            history,
            tenant,
            query.company_id,
            root,
            start,
            observation_end,
            actor if query.scope_kind == "SELF" else query.employee_ref,
            checked_at=now,
        )
        if not joined.enabled:
            joined = None

        def collect(selected_root):
            if joined is not None:
                return joined.collect(selected_root, start, observation_end)
            rows, graphs, completeness = self._collect(
                history, tenant, selected_root, start, observation_end
            )
            if not native_root_covers_interval(
                sessions, tenant, selected_root, start, observation_end
            ):
                completeness.add("UNPROVEN_GAPS")
            return rows, graphs, completeness

        rows, graphs, completeness = collect(root)
        team_rows = None
        scope_binding = {
            "actor_profile_version": actor_profile["version"],
            "company": {
                key: value
                for key, value in company_context.items()
                if key not in {"effective_at", "authority_hash"}
            },
        }
        if query.scope_kind == "TEAM":
            observer = EosOrganizationObservationAuthorizationService(
                self._authorization,
                organization,
                history,
                required_scope=query.action,
                clock=lambda: now,
            )
            team = (
                observer.authorize_and_resolve_interval(
                    tenant_id=tenant,
                    actor_subject_id=actor,
                    period_start=start,
                    period_end=observation_end,
                    query_semantics={
                        "operation_id": "ORGANIZATION.ATTENDANCE_ROSTER.RESOLVE"
                    },
                    organization_hint=query.organization_hint,
                )
                if joined is None
                else {
                    "receipt": observer.resolve_current_scope(
                        tenant_id=tenant,
                        actor_subject_id=actor,
                        organization_hint=query.organization_hint,
                    )
                }
            )
            if team["receipt"]["oa_current_authority_hash"] != revision:
                raise HrWorkforceAuthorityError(
                    "HR_AUTHORITY_CHANGED", "OA authority changed during resolution"
                )
            team_root = team["receipt"]["root_org_unit_id"]
            scope_binding["leadership"] = {
                key: team["receipt"][key]
                for key in (
                    "root_org_unit_id",
                    "current_leadership_assignment_ref",
                    "current_leadership_assignment_version",
                )
            }
            current = history.resolve_observation(
                tenant_id=tenant,
                root_org_unit_id=team_root,
                observation_time=now,
                roster_limit=1,
            )
            if root not in {
                row["org_unit_id"] for row in [current["root"], *current["ancestors"]]
            }:
                raise HrWorkforceAuthorityError(
                    "HR_TEAM_COMPANY_DENIED",
                    "Leadership belongs to another company",
                    403,
                )
            team_rows, team_graphs, team_complete = collect(team_root)
            graphs += team_graphs
            completeness.update(team_complete)
        grouped = {}
        for row in rows:
            subject = row["principal_id"]
            if row["principal_ref_type"] != "oa.user":
                continue
            if query.scope_kind == "SELF" and subject != actor:
                continue
            if query.employee_ref is not None and subject != query.employee_ref:
                continue
            intervals = [row] if team_rows is None else _intersect(row, team_rows)
            for interval in intervals:
                grouped.setdefault(subject, []).append(_interval(interval))
        if len(grouped) > MAX_EMPLOYEES:
            raise HrWorkforceAuthorityError(
                "HR_ROSTER_LIMIT_EXCEEDED", "Narrow the attendance roster selector"
            )
        items = []
        for subject, intervals in sorted(grouped.items()):
            profile = employees.get_profile(tenant_id=tenant, subject_id=subject)
            if profile is None:
                raise HrWorkforceAuthorityError(
                    "HR_EMPLOYEE_MAPPING_UNPROVEN",
                    "Roster employee mapping is incomplete",
                )
            if (
                query.action
                in {
                    "hr:leave-entitlement:issue",
                    "hr:leave-entitlement:adjust",
                    "hr:work-schedule:write",
                    "hr:attendance-source:write",
                }
                and profile["status"] != "ACTIVE"
            ):
                raise HrWorkforceAuthorityError(
                    "HR_EMPLOYEE_INACTIVE",
                    "Active target employee is required for this command",
                    403,
                )
            if query.action in {
                "hr:work-schedule:write",
                "hr:attendance-source:write",
                "hr:leave-entitlement:issue",
                "hr:leave-entitlement:adjust",
            }:
                # Historical membership cannot authorize current employee commands.
                target = organization.resolve_subject_company_context(
                    tenant_id=tenant, subject_id=subject, effective_at=now
                )
                if target["company_id"] != str(query.company_id):
                    raise HrWorkforceAuthorityError(
                        "HR_CURRENT_EMPLOYEE_SCOPE_DENIED",
                        "Target employee is outside current company authority",
                        403,
                    )
                scope_binding.setdefault("current_targets", []).append(
                    {
                        key: value
                        for key, value in target.items()
                        if key not in {"effective_at", "authority_hash"}
                    }
                )
            items.append(
                {
                    "employee_ref": subject,
                    "employee_id": profile["employee_id"],
                    "profile_version": profile["version"],
                    "display_name": profile["display_name"],
                    "intervals": intervals,
                }
            )
        if not items:
            raise HrWorkforceAuthorityError(
                "HR_WORKFORCE_NOT_FOUND",
                "No verified employee exists in this scope and period",
                404,
            )
        query_hash = hr_authority_query_hash(tenant, actor, query)
        source_body = {
            "domain": "eos.hr-workforce-source.v1",
            "query_hash": query_hash,
            "company_version": company["version"],
            "current_scope_binding": scope_binding,
            "observed_until": observation_end.isoformat(),
            "items": items,
            "graphs": sorted(set(graphs)),
            "history_completeness": sorted(completeness),
            "period_complete": end <= observation_end,
        }
        if joined is not None:
            source_body["governed_history"] = joined.source_binding
        source_hash = semantic_sha256_hash_ref(source_body)
        if query.source_hash is not None and query.source_hash != source_hash:
            raise HrWorkforceAuthorityError(
                "HR_ROSTER_SOURCE_CHANGED", "Roster source changed; restart pagination"
            )
        offset = (query.page - 1) * query.page_size
        result = {
            "schema_version": "eos.hr-roster-authority.v1",
            "tenant_id": tenant,
            "actor_subject_id": actor,
            "company_id": str(query.company_id),
            "scope_kind": query.scope_kind,
            "action": query.action,
            "period_start": query.period_start,
            "period_end": query.period_end,
            "query_hash": query_hash,
            "source_hash": source_hash,
            "business_timezone": company["business_timezone"],
            "observed_until": observation_end,
            "history_complete": bool(completeness)
            and completeness <= {"COMPLETE", "COMPLETE_FROM_FOUNDATION"},
            "period_complete": end <= observation_end,
            "authorization": {
                "revision_hash": revision,
                "checked_at": now,
                "expires_at": now + timedelta(seconds=60),
                "company_authority_hash": company_context["authority_hash"],
            },
            "page": query.page,
            "page_size": query.page_size,
            "total_count": len(items),
            "has_next": offset + query.page_size < len(items),
            "items": items[offset : offset + query.page_size],
        }
        if joined is not None:
            if self._authorize(tenant, actor, query.action) != revision:
                raise HrWorkforceAuthorityError(
                    "HR_AUTHORITY_CHANGED", "OA authority changed during resolution"
                )
            result.update(
                schema_version="eos.hr-roster-authority.v2",
                source_admissions=joined.proofs,
                display_name_basis="CURRENT_DIRECTORY",
                coverage={
                    "interval_start": start,
                    "interval_end": observation_end,
                    "complete": result["history_complete"],
                    "evidence_digest": semantic_sha256_hash_ref(source_body),
                },
            )
            return HrHistoricalRosterAuthority.model_validate(result).model_dump(
                mode="json"
            )
        return HrRosterAuthority.model_validate(result).model_dump(mode="json")

    @staticmethod
    def _collect(history, tenant, root, start, end):
        rows = []
        cursor = None
        seen = set()
        graphs = None
        completeness = set()
        while True:
            page = history.resolve_interval_observation(
                tenant_id=tenant,
                root_org_unit_id=root,
                period_start=start,
                period_end=end,
                membership_kinds=("PRIMARY",),
                roster_limit=100,
                roster_cursor=cursor,
            )
            page_graphs = page["organization_graph_digests"]
            if graphs is not None and graphs != page_graphs:
                raise HrWorkforceAuthorityError(
                    "HR_ROSTER_SOURCE_CHANGED", "Organization source changed"
                )
            graphs = page_graphs
            completeness.update(page["history_completeness"])
            rows.extend(page["roster_intervals"])
            if len(rows) > MAX_INTERVALS:
                raise HrWorkforceAuthorityError(
                    "HR_ROSTER_LIMIT_EXCEEDED", "Narrow the attendance roster selector"
                )
            cursor = page["next_roster_cursor"]
            if cursor is None:
                return rows, graphs, completeness
            if cursor in seen:
                raise HrWorkforceAuthorityError(
                    "HR_ROSTER_CURSOR_INVALID", "Organization cursor repeated"
                )
            seen.add(cursor)


def _interval(row):
    if "sources" in row:
        return {
            key: row[key]
            for key in ("org_unit_id", "interval_start", "interval_end", "sources")
        }
    return {
        "org_unit_id": row["org_unit_id"],
        "membership_id": row["org_membership_id"],
        "source_version": row["source_version"],
        "interval_start": row["interval_start"],
        "interval_end": row["interval_end"],
        "source_event_hash": row["source_event_hash"],
    }


def _intersect(row, team_rows):
    result = []
    start = datetime.fromisoformat(row["interval_start"])
    end = datetime.fromisoformat(row["interval_end"])
    for team in team_rows:
        if team["principal_id"] != row["principal_id"] or (
            team.get("org_unit_id") != row["org_unit_id"]
            if "sources" in row
            else team["org_membership_id"] != row["org_membership_id"]
        ):
            continue
        left = max(start, datetime.fromisoformat(team["interval_start"]))
        right = min(end, datetime.fromisoformat(team["interval_end"]))
        if left < right:
            result.append(
                {
                    **row,
                    "interval_start": left.isoformat(),
                    "interval_end": right.isoformat(),
                }
            )
    return result
