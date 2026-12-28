"""Read-only, provenance-preserving union of LIVE and approved historical facts."""

from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise

from nex_runtime.hr_historical_authority_contracts import HistoricalAdmissionProof
from nex_runtime.organization_history_contracts import (
    HISTORY_DOCUMENT_TYPE,
    OrganizationHistoryInputV2,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import select

from .electronic_approval_catalog import (
    SqlAlchemyEosElectronicApprovalCatalogRepository,
)
from .electronic_approval_documents import (
    EOS_EA_DOCUMENT_TABLE,
    SqlAlchemyEosElectronicApprovalDocumentRepository,
)
from .organization_history import (
    EOS_ORG_MEMBERSHIP_HISTORY_TABLE,
    EOS_ORG_UNIT_HISTORY_TABLE,
    _effective_at,
    _ensure_aware,
    _interval_boundaries,
    _latest_rows_at,
    _organization_ancestors,
    _organization_scope_ids,
    _semantic,
)
from .organization_history_admission import (
    EosOrganizationHistoryAdmissionService,
    HistoryAdmissionError,
    parse_history_payload,
    require_history_definition,
)

MAX_SOURCES = 100
MAX_NATIVE_ROWS = 20000
MAX_INTERVALS = 5000


def native_root_covers_interval(sessions, tenant, root, start, end):
    with sessions() as session:
        rows = list(
            session.execute(
                select(EOS_ORG_UNIT_HISTORY_TABLE)
                .where(
                    EOS_ORG_UNIT_HISTORY_TABLE.c.tenant_id == tenant,
                    EOS_ORG_UNIT_HISTORY_TABLE.c.org_unit_id == root,
                    EOS_ORG_UNIT_HISTORY_TABLE.c.effective_at < end,
                )
                .order_by(
                    EOS_ORG_UNIT_HISTORY_TABLE.c.effective_at,
                    EOS_ORG_UNIT_HISTORY_TABLE.c.source_version,
                )
                .limit(MAX_NATIVE_ROWS + 1)
            ).mappings()
        )
    if len(rows) > MAX_NATIVE_ROWS:
        raise HistoricalWorkforceError(
            "HR_HISTORY_SOURCE_LIMIT", "Native root history bound exceeded"
        )
    boundaries = _interval_boundaries(start, end, rows, [])
    for left, _right in pairwise(boundaries):
        row = _latest_rows_at(
            rows, identity_column="org_unit_id", observed_at=left
        ).get(root)
        if row is None or not _effective_at(
            row,
            status_field="org_status",
            from_field="unit_valid_from",
            to_field="unit_valid_to",
            observed_at=left,
        ):
            return False
    return True


class HistoricalWorkforceError(RuntimeError):
    def __init__(self, code, detail, status_code=409):
        self.code, self.detail, self.status_code = code, detail, status_code
        super().__init__(detail)


@dataclass(frozen=True)
class AdmittedSource:
    document_id: str
    source: object
    proof: HistoricalAdmissionProof
    activation: dict


def _validate_corrections(sources):
    for item in sources.values():
        visited = {item.document_id}
        newer = item
        previous = item.source.supersedes_document_id
        while previous is not None:
            key = str(previous)
            if key not in sources or key in visited:
                raise HistoricalWorkforceError(
                    "HR_HISTORY_CORRECTION_UNPROVEN",
                    "Historical correction ancestry is unproven",
                )
            visited.add(key)
            parent = sources[key]
            if parent.proof.admitted_at >= newer.proof.admitted_at:
                raise HistoricalWorkforceError(
                    "HR_HISTORY_CORRECTION_UNPROVEN",
                    "Correction must follow the approved predecessor",
                )
            newer = parent
            previous = parent.source.supersedes_document_id


class GovernedWorkforceHistory:
    def __init__(
        self,
        sessions,
        native,
        tenant,
        company,
        company_root,
        start,
        end,
        employee,
        *,
        checked_at=None,
    ):
        self.sessions, self.native = sessions, native
        self.tenant, self.company, self.company_root = tenant, company, company_root
        self.start, self.end, self.employee = start, end, employee
        self.checked_at = checked_at or datetime.now(UTC)
        self.sources = self._load()
        self.units = self.memberships = None
        self.coverage_complete = True

    @property
    def enabled(self):
        return any(
            item.source.valid_from < self.end and item.source.valid_until > self.start
            for item in self.sources.values()
        )

    def _load(self):
        documents = SqlAlchemyEosElectronicApprovalDocumentRepository(self.sessions)
        catalog = SqlAlchemyEosElectronicApprovalCatalogRepository(self.sessions)
        with self.sessions() as session:
            identifiers = list(
                session.scalars(
                    select(EOS_EA_DOCUMENT_TABLE.c.document_id)
                    .where(
                        EOS_EA_DOCUMENT_TABLE.c.tenant_id == self.tenant,
                        EOS_EA_DOCUMENT_TABLE.c.company_id == str(self.company),
                        EOS_EA_DOCUMENT_TABLE.c.document_type_code
                        == HISTORY_DOCUMENT_TYPE,
                        EOS_EA_DOCUMENT_TABLE.c.state == "APPROVED",
                    )
                    .order_by(EOS_EA_DOCUMENT_TABLE.c.document_id)
                    .limit(MAX_SOURCES + 1)
                )
            )
            if len(identifiers) > MAX_SOURCES:
                raise HistoricalWorkforceError(
                    "HR_HISTORY_SOURCE_LIMIT",
                    "Historical admission source bound exceeded",
                )
            result = {}
            for identifier in identifiers:
                row = (
                    session.execute(
                        select(EOS_EA_DOCUMENT_TABLE).where(
                            EOS_EA_DOCUMENT_TABLE.c.tenant_id == self.tenant,
                            EOS_EA_DOCUMENT_TABLE.c.document_id == identifier,
                        )
                    )
                    .mappings()
                    .one()
                )
                document = documents.get_owner(
                    tenant_id=self.tenant,
                    document_id=str(identifier),
                    owner_subject_id=row["owner_subject_id"],
                )
                definition = catalog.get_definition(
                    tenant_id=self.tenant, definition_id=document["definition_id"]
                )
                try:
                    if definition is None:
                        raise ValueError("Historical definition is unavailable")
                    require_history_definition(definition)
                    source = parse_history_payload(
                        document["current_revision"]["payload"]
                    )
                    if str(source.root_org_unit_id) != self.company_root:
                        raise ValueError("Company root identity differs")
                    proof = HistoricalAdmissionProof.model_validate(
                        EosOrganizationHistoryAdmissionService.approved_authority(
                            session, document, definition, source
                        )
                    )
                    if proof.tenant_id != self.tenant or str(proof.company_id) != str(
                        self.company
                    ):
                        raise ValueError("Historical admission identity differs")
                except (
                    ValueError,
                    HistoryAdmissionError,
                    KeyError,
                    TypeError,
                ) as error:
                    raise HistoricalWorkforceError(
                        "HR_HISTORY_ADMISSION_INVALID",
                        "Historical admission binding is invalid",
                    ) from error
                result[str(identifier)] = AdmittedSource(
                    str(identifier), source, proof, definition["activation"]
                )
        _validate_corrections(result)
        return result

    @property
    def proofs(self):
        return [
            item.proof.model_dump(mode="json")
            for _, item in sorted(self.sources.items())
        ]

    @property
    def source_binding(self):
        return [
            {
                "proof": item.proof.model_dump(mode="json"),
                "activation": {
                    key: _semantic(item.activation[key])
                    for key in ("state", "version", "effective_from", "effective_until")
                },
            }
            for _, item in sorted(self.sources.items())
        ]

    def _at(self, at):
        active = {
            key: item
            for key, item in self.sources.items()
            if item.source.valid_from <= at < item.source.valid_until
        }
        superseded = set()
        for item in active.values():
            previous = item.source.supersedes_document_id
            while previous is not None:
                superseded.add(str(previous))
                previous = self.sources[str(previous)].source.supersedes_document_id
        selected = [
            item for key, item in sorted(active.items()) if key not in superseded
        ]
        if any(
            item.activation["state"] != "ACTIVE"
            or item.activation["effective_from"] is None
            or _ensure_aware(item.activation["effective_from"]) > self.checked_at
            or (
                item.activation["effective_until"] is not None
                and _ensure_aware(item.activation["effective_until"]) <= self.checked_at
            )
            for item in selected
        ):
            raise HistoricalWorkforceError(
                "HR_HISTORY_SOURCE_INACTIVE",
                "Historical source consumption is inactive",
            )
        return selected

    def _native_rows(self):
        if self.units is None:
            with self.sessions() as session:
                self.units, self.memberships = (
                    list(
                        session.execute(
                            select(table)
                            .where(
                                table.c.tenant_id == self.tenant,
                                table.c.effective_at < self.end,
                            )
                            .order_by(table.c.effective_at, table.c.source_version)
                            .limit(MAX_NATIVE_ROWS + 1)
                        ).mappings()
                    )
                    for table in (
                        EOS_ORG_UNIT_HISTORY_TABLE,
                        EOS_ORG_MEMBERSHIP_HISTORY_TABLE,
                    )
                )
            if len(self.units) + len(self.memberships) > MAX_NATIVE_ROWS:
                raise HistoricalWorkforceError(
                    "HR_HISTORY_SOURCE_LIMIT", "Native history row bound exceeded"
                )

    def collect(self, root, start, end):
        self._native_rows()
        boundaries = set(_interval_boundaries(start, end, self.units, self.memberships))
        for item in self.sources.values():
            for fact in (
                item.source,
                *item.source.organizations,
                *item.source.memberships,
            ):
                boundaries.update(
                    at for at in (fact.valid_from, fact.valid_until) if start < at < end
                )
        rows, graphs = [], []
        complete, root_seen = True, False
        for left, right in pairwise(sorted(boundaries)):
            members, graph, segment_complete, present = self._segment(root, left, right)
            rows.extend(members)
            graphs.append(graph)
            complete = complete and segment_complete
            root_seen = root_seen or present
            if len(rows) > MAX_INTERVALS:
                raise HistoricalWorkforceError(
                    "HR_ROSTER_LIMIT_EXCEEDED", "Narrow the attendance roster selector"
                )
        if not root_seen:
            raise HistoricalWorkforceError(
                "HISTORICAL_ORGANIZATION_NOT_EFFECTIVE",
                "Organization is not proven during the interval",
                404,
            )
        self.coverage_complete = self.coverage_complete and complete
        return rows, sorted(set(graphs)), {"COMPLETE" if complete else "UNPROVEN_GAPS"}

    def _segment(self, root, left, right):
        selected = self._at(left)
        latest = _latest_rows_at(
            self.units, identity_column="org_unit_id", observed_at=left
        )
        units, claims, unit_sources = {}, {}, []
        native_complete = False
        for key, row in latest.items():
            live = _effective_at(
                row,
                status_field="org_status",
                from_field="unit_valid_from",
                to_field="unit_valid_to",
                observed_at=left,
            )
            claim = (
                str(row["parent_org_unit_id"]) if row["parent_org_unit_id"] else None,
                row["org_unit_type"],
                live,
            )
            claims[key] = claim
            if live:
                units[key] = {
                    "org_unit_id": key,
                    "parent_org_unit_id": claim[0],
                    "org_unit_type": claim[1],
                }
        if self.company_root in units:
            native_complete = all(
                row["history_completeness"] in {"COMPLETE", "COMPLETE_FROM_FOUNDATION"}
                for row in latest.values()
            )
            # A backfilled current row cannot certify a pre-foundation gap.
            with self.sessions() as session:
                from .organization_history import EosOrganizationHistoryError

                try:
                    self.native._require_no_partial_gap(
                        session, tenant_id=self.tenant, observed_at=left
                    )
                except EosOrganizationHistoryError:
                    native_complete = False
        for item in selected:
            for fact in item.source.organizations:
                if not fact.valid_from <= left < fact.valid_until:
                    continue
                key = str(fact.org_unit_id)
                claim = (
                    str(fact.parent_org_unit_id) if fact.parent_org_unit_id else None,
                    fact.org_unit_type,
                    fact.status == "ACTIVE",
                )
                if key in claims and claims[key] != claim:
                    raise HistoricalWorkforceError(
                        "HR_HISTORY_FACT_CONFLICT", "Organization facts conflict"
                    )
                claims[key] = claim
                if claim[2]:
                    units[key] = {
                        "org_unit_id": key,
                        "parent_org_unit_id": claim[0],
                        "org_unit_type": claim[1],
                    }
                unit_sources.append(
                    (
                        key,
                        item.proof.admission_hash,
                        semantic_sha256_hash_ref(fact.model_dump(mode="json")),
                    )
                )
        company_ids = set()
        if self.company_root in units:
            company_ids = _organization_scope_ids(
                units, root_id=self.company_root, include_descendants=True
            )
            for key in company_ids:
                _organization_ancestors(units, units[key])
        scope = (
            _organization_scope_ids(units, root_id=root, include_descendants=True)
            if root in company_ids
            else set()
        )
        primaries = {}

        def add(subject, org, source):
            previous = primaries.get(subject)
            if previous and previous["org_unit_id"] != org:
                raise HistoricalWorkforceError(
                    "HR_HISTORY_FACT_CONFLICT", "Primary membership facts conflict"
                )
            record = primaries.setdefault(subject, {"org_unit_id": org, "sources": []})
            if source not in record["sources"]:
                record["sources"].append(source)

        native_members = _latest_rows_at(
            self.memberships, identity_column="org_membership_id", observed_at=left
        )
        native_positives = set()
        for key, row in native_members.items():
            if (
                row["principal_ref_type"] == "oa.user"
                and row["membership_kind"] == "PRIMARY"
                and str(row["org_unit_id"]) in company_ids
                and _effective_at(
                    row,
                    status_field="membership_status",
                    from_field="membership_valid_from",
                    to_field="membership_valid_to",
                    observed_at=left,
                )
            ):
                native_positives.add((row["principal_id"], str(row["org_unit_id"])))
                add(
                    row["principal_id"],
                    str(row["org_unit_id"]),
                    {
                        "source_kind": "LIVE_HISTORY",
                        "membership_id": key,
                        "source_version": row["source_version"],
                        "source_event_hash": row["source_event_hash"],
                    },
                )
        for item in selected:
            for fact in item.source.memberships:
                if (
                    fact.membership_kind != "PRIMARY"
                    or not fact.valid_from <= left < fact.valid_until
                ):
                    continue
                if (
                    fact.subject_id,
                    str(fact.org_unit_id),
                ) not in native_positives and any(
                    row["principal_ref_type"] == "oa.user"
                    and row["principal_id"] == fact.subject_id
                    and row["membership_kind"] == "PRIMARY"
                    and str(row["org_unit_id"]) == str(fact.org_unit_id)
                    and not _effective_at(
                        row,
                        status_field="membership_status",
                        from_field="membership_valid_from",
                        to_field="membership_valid_to",
                        observed_at=left,
                    )
                    for row in native_members.values()
                ):
                    raise HistoricalWorkforceError(
                        "HR_HISTORY_FACT_CONFLICT",
                        "Historical membership conflicts with an explicit LIVE end",
                    )
                if str(fact.org_unit_id) not in company_ids:
                    raise HistoricalWorkforceError(
                        "HR_HISTORY_COVERAGE_INCOMPLETE",
                        "Historical membership has no company ancestry",
                    )
                add(
                    fact.subject_id,
                    str(fact.org_unit_id),
                    {
                        "source_kind": "GOVERNED_HISTORY",
                        "document_id": item.document_id,
                        "document_revision": item.proof.document_revision,
                        "source_record_ref": fact.source_record_ref,
                        "record_hash": semantic_sha256_hash_ref(
                            fact.model_dump(mode="json")
                        ),
                        "admission_hash": item.proof.admission_hash,
                    },
                )
        covered = native_complete and bool(company_ids)
        for item in selected:
            if isinstance(item.source, OrganizationHistoryInputV2):
                population = set(item.source.population_subject_ids)
                active = {
                    fact.subject_id: str(fact.org_unit_id)
                    for fact in item.source.memberships
                    if fact.membership_kind == "PRIMARY"
                    and fact.valid_from <= left < fact.valid_until
                }
                exhaustive = item.source.coverage.scope == "COMPANY_ROSTER"
                if any(
                    (exhaustive or subject in population)
                    and active.get(subject) != member["org_unit_id"]
                    for subject, member in primaries.items()
                ):
                    raise HistoricalWorkforceError(
                        "HR_HISTORY_FACT_CONFLICT",
                        "Exhaustive membership coverage conflicts",
                    )
                covered = covered or exhaustive or self.employee in population
            elif self.employee is not None:
                covered = covered or any(
                    fact.subject_id == self.employee
                    and fact.membership_kind == "PRIMARY"
                    and fact.valid_from <= left < fact.valid_until
                    for fact in item.source.memberships
                )
        graph = semantic_sha256_hash_ref(
            {
                "root": root,
                "units": [units[key] for key in sorted(company_ids)],
                "native_versions": [
                    (key, row["source_event_hash"])
                    for key, row in sorted(latest.items())
                    if key in company_ids
                ],
                "admitted_units": unit_sources,
                "coverage_complete": covered,
            }
        )
        members = [
            {
                "principal_ref_type": "oa.user",
                "principal_id": subject,
                "org_unit_id": member["org_unit_id"],
                "interval_start": left.isoformat(),
                "interval_end": right.isoformat(),
                "sources": sorted(member["sources"], key=semantic_sha256_hash_ref),
            }
            for subject, member in sorted(primaries.items())
            if member["org_unit_id"] in scope
        ]
        return members, graph, covered, root in company_ids
