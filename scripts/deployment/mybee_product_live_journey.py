from __future__ import annotations

import fcntl
import json
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from nex_runtime.semantic_hashes import canonical_json, semantic_sha256_hash_ref

PROFILE_SCHEMA_VERSION = "mybee_product_live_profile.v1"
CA00U_PROFILE_SCHEMA_VERSION = "mybee_product_live_profile.v2"
SUPPORTED_PROFILE_SCHEMA_VERSIONS = (
    PROFILE_SCHEMA_VERSION,
    CA00U_PROFILE_SCHEMA_VERSION,
)
RUN_SCHEMA_VERSION = "mybee_product_live_journey_run.v1"
STAGE_RECEIPT_SCHEMA_VERSION = "mybee_product_live_journey_stage_receipt.v1"
PROFILE_FILE_ENV = "NEX_MYBEE_LIVE_PROFILE_FILE"
INITIAL_PASSWORD_FILE_ENV = "NEX_MYBEE_LIVE_INITIAL_PASSWORD_FILE"
CHECKPOINT_ROOT_ENV = "NEX_MYBEE_LIVE_CHECKPOINT_ROOT"
CANONICAL_STAGES = tuple(f"TEST_MYBEE_{index:03d}" for index in range(1, 9))
REQUIRED_ORGANIZATION_ALIASES = frozenset(
    {"company", "research", "manufacturing", "telecom", "management", "quality"}
)
REQUIRED_ACTOR_ALIASES = frozenset(
    {
        "tenant_admin",
        "ceo",
        "research_group_lead",
        "accounting_team_lead",
        "research_team_lead",
        "requester",
        "telecom_team_lead",
        "telecom_employee",
    }
)
TERMINAL_STAGE_STATUSES = frozenset({"PASSED", "FAILED_RETRYABLE", "FAILED_TERMINAL"})
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_TENANT_ID = re.compile(r"^[A-Z0-9]{4}$")
_FORBIDDEN_RECEIPT_KEY_PARTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "authorization",
    "cookie",
    "database_url",
    "email",
    "phone",
    "raw_prompt",
    "private_object",
    "object_ref",
)


@dataclass(frozen=True)
class ProductLiveJourneyError(Exception):
    error_code: str
    detail: str

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class ProtectedLiveProfile:
    profile: Mapping[str, Any]
    profile_hash: str
    initial_password: str = field(repr=False)

    def receipt(self) -> dict[str, Any]:
        profile_schema_version = str(self.profile["schema_version"])
        receipt = {
            "schema_version": "mybee_product_live_profile_admission.v1",
            "profile_id": str(self.profile["profile_id"]),
            "profile_hash": self.profile_hash,
            "tenant_id": str(self.profile["tenant"]["tenant_id"]),
            "organization_aliases": sorted(
                str(value["alias"]) for value in self.profile["organizations"]
            ),
            "actor_aliases": sorted(
                str(value["alias"]) for value in self.profile["actors"]
            ),
            "credential_source": "PROTECTED_FILE",
            "secret_included": False,
            "contact_values_included": False,
        }
        if profile_schema_version == CA00U_PROFILE_SCHEMA_VERSION:
            receipt.update(
                schema_version="mybee_product_live_profile_admission.v2",
                profile_schema_version=profile_schema_version,
            )
        return receipt


def admit_live_profile(
    environ: Mapping[str, str],
    *,
    schema_path: Path,
    expected_tenant_id: str | None = None,
    required_schema_version: str | None = None,
) -> ProtectedLiveProfile:
    profile_path = _required_secure_file(environ, PROFILE_FILE_ENV)
    password_path = _required_secure_file(environ, INITIAL_PASSWORD_FILE_ENV)
    if profile_path == password_path:
        raise ProductLiveJourneyError(
            "mybee_live_profile.secret_not_separated",
            "profile and initial password must use different protected files",
        )
    profile = _load_json_object(profile_path, max_bytes=262_144)
    schema = _load_json_object(schema_path, max_bytes=262_144)
    try:
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(profile)
    except ValidationError as exc:
        raise ProductLiveJourneyError(
            "mybee_live_profile.schema_invalid",
            f"live profile does not satisfy the admitted schema: {exc.message}",
        ) from exc
    schema_version = str(profile.get("schema_version") or "")
    if schema_version not in SUPPORTED_PROFILE_SCHEMA_VERSIONS:
        raise ProductLiveJourneyError(
            "mybee_live_profile.schema_version_unsupported",
            "live profile schema version is not supported",
        )
    if required_schema_version is not None and schema_version != required_schema_version:
        raise ProductLiveJourneyError(
            "mybee_live_profile.schema_version_mismatch",
            "live profile schema version does not match the required acceptance profile",
        )
    tenant_id = str(profile["tenant"]["tenant_id"])
    if expected_tenant_id is not None and tenant_id != expected_tenant_id:
        raise ProductLiveJourneyError(
            "mybee_live_profile.tenant_mismatch",
            "live profile tenant does not match the admitted journey tenant",
        )
    _require_alias_inventory(
        profile["organizations"],
        required=REQUIRED_ORGANIZATION_ALIASES,
        kind="organization",
    )
    _require_alias_inventory(
        profile["actors"], required=REQUIRED_ACTOR_ALIASES, kind="actor"
    )
    _require_expenses_within_project_window(profile)
    _require_expense_semantics(profile)
    if schema_version == CA00U_PROFILE_SCHEMA_VERSION:
        _require_v2_semantics(profile)
    password = password_path.read_text(encoding="utf-8").rstrip("\r\n")
    if not 8 <= len(password) <= 512 or password.strip() != password:
        raise ProductLiveJourneyError(
            "mybee_live_profile.initial_password_invalid",
            "initial password must be a bounded non-blank protected value",
        )
    hash_domain = (
        "MYBEE-PRODUCT-LIVE-PROFILE-V1"
        if schema_version == PROFILE_SCHEMA_VERSION
        else "MYBEE-PRODUCT-LIVE-PROFILE-V2"
    )
    profile_hash = semantic_sha256_hash_ref({"domain": hash_domain, "profile": profile})
    return ProtectedLiveProfile(
        profile=profile,
        profile_hash=profile_hash,
        initial_password=password,
    )


def _require_expenses_within_project_window(profile: Mapping[str, Any]) -> None:
    project = profile["scenarios"]["project"]
    start_date = date.fromisoformat(str(project["start_date"]))
    end_date = date.fromisoformat(str(project["end_date"]))
    for expense_id, expense in profile["scenarios"]["expenses"].items():
        expense_date = date.fromisoformat(str(expense["expense_date"]))
        if not start_date <= expense_date <= end_date:
            raise ProductLiveJourneyError(
                "mybee_live_profile.expense_outside_project_window",
                f"expense {expense_id} is outside the Project operating window",
            )


def _require_expense_semantics(profile: Mapping[str, Any]) -> None:
    for expense_id, expense in profile["scenarios"]["expenses"].items():
        if expense["source_kind"] != expense["settlement_method"]:
            raise ProductLiveJourneyError(
                "mybee_live_profile.expense_semantics_conflict",
                f"expense {expense_id} source kind conflicts with settlement method",
            )


def _require_v2_semantics(profile: Mapping[str, Any]) -> None:
    actors = tuple(profile["actors"])
    actor_aliases = {str(actor["alias"]) for actor in actors}
    positions = {str(actor["position_type"]) for actor in actors}
    authorities = {
        str(authority)
        for actor in actors
        for authority in actor["authority_profiles"]
    }
    organizations = tuple(profile["organizations"])
    organization_aliases = {str(item["alias"]) for item in organizations}
    for organization in organizations:
        parent = organization.get("parent_alias")
        if parent is not None and str(parent) not in organization_aliases:
            raise ProductLiveJourneyError(
                "mybee_live_profile.organization_parent_unknown",
                "organization parent selector does not resolve",
            )
    for actor in actors:
        if str(actor["organization_alias"]) not in organization_aliases:
            raise ProductLiveJourneyError(
                "mybee_live_profile.actor_organization_unknown",
                "actor organization selector does not resolve",
            )

    scenarios = profile["scenarios"]
    project = scenarios["project"]
    project_actor_aliases = {
        str(project["owner_alias"]),
        str(project["manager_alias"]),
        *(str(value) for value in project["member_aliases"]),
    }
    if not project_actor_aliases <= actor_aliases:
        raise ProductLiveJourneyError(
            "mybee_live_profile.project_actor_unknown",
            "Project actor selector does not resolve",
        )
    for line_name, selectors in project["participation_lines"].items():
        _require_selectors(
            selectors,
            line_name=line_name,
            actor_aliases=actor_aliases,
            positions=positions,
            authorities=authorities,
        )

    budget = project["budget_intent"]
    posting_policy = budget.get("posting_policy")
    total = Decimal(str(budget["total_amount"]))
    lines = tuple(budget["account_lines"])
    if budget["mode"] == "ROUGH" and lines:
        raise ProductLiveJourneyError(
            "mybee_live_profile.rough_budget_has_account_lines",
            "ROUGH Budget intent cannot contain Account detail lines",
        )
    if budget["mode"] == "ACCOUNT_DETAILED":
        if not lines:
            raise ProductLiveJourneyError(
                "mybee_live_profile.detailed_budget_lines_required",
                "ACCOUNT_DETAILED Budget intent requires Account lines",
            )
        account_codes = [str(line["account_code"]) for line in lines]
        if len(account_codes) != len(set(account_codes)):
            raise ProductLiveJourneyError(
                "mybee_live_profile.budget_account_duplicate",
                "Budget Account lines must be unique",
            )
        if sum(Decimal(str(line["amount"])) for line in lines) != total:
            raise ProductLiveJourneyError(
                "mybee_live_profile.budget_total_mismatch",
                "Budget Account line sum must equal the total amount",
            )
        partitions = tuple(line.get("partition_intent") for line in lines)
        if any(value == "MOTHER_DIRECT" for value in partitions) and posting_policy != (
            "MOTHER_AND_CHILD"
        ):
            raise ProductLiveJourneyError(
                "mybee_live_profile.mother_direct_policy_invalid",
                "MOTHER_DIRECT Budget lines require MOTHER_AND_CHILD posting policy",
            )
        if posting_policy is None and any(value is not None for value in partitions):
            raise ProductLiveJourneyError(
                "mybee_live_profile.partition_without_policy",
                "Budget partition intent requires an explicit posting policy",
            )

    for scenario_name, expected_stages in (
        ("proposal_two_stage", 2),
        ("proposal_three_stage", 3),
    ):
        proposal = scenarios[scenario_name]
        expectation = proposal["approval_expectation"]
        if int(expectation["decision_stage_count"]) != expected_stages:
            raise ProductLiveJourneyError(
                "mybee_live_profile.proposal_stage_count_invalid",
                f"{scenario_name} requires exactly {expected_stages} decision stages",
            )
        rejection_stage = expectation.get("rejection_stage")
        if rejection_stage is not None and int(rejection_stage) > expected_stages:
            raise ProductLiveJourneyError(
                "mybee_live_profile.proposal_rejection_stage_invalid",
                "proposal rejection stage exceeds the decision line",
            )
        for line_name in ("consent", "reference"):
            _require_selectors(
                expectation[f"{line_name}_selectors"],
                line_name=line_name,
                actor_aliases=actor_aliases,
                positions=positions,
                authorities=authorities,
            )

    project_start = date.fromisoformat(str(project["start_date"]))
    project_end = date.fromisoformat(str(project["end_date"]))
    pnl = scenarios["project_pnl"]
    pnl_start = date.fromisoformat(str(pnl["period_start"]))
    pnl_end = date.fromisoformat(str(pnl["period_end"]))
    if not project_start <= pnl_start <= pnl_end <= project_end:
        raise ProductLiveJourneyError(
            "mybee_live_profile.pnl_period_outside_project",
            "Project P&L period must be inside the Project operating window",
        )


def _require_selectors(
    selectors: Sequence[Mapping[str, Any]],
    *,
    line_name: str,
    actor_aliases: set[str],
    positions: set[str],
    authorities: set[str],
) -> None:
    identities = [
        (str(selector["selector_type"]), str(selector["selector_value"]))
        for selector in selectors
    ]
    if len(identities) != len(set(identities)):
        raise ProductLiveJourneyError(
            "mybee_live_profile.participant_selector_duplicate",
            f"{line_name} participant selectors must be unique",
        )
    for selector_type, selector_value in identities:
        known = {
            "ACTOR_ALIAS": actor_aliases,
            "POSITION_TYPE": positions,
            "AUTHORITY_PROFILE": authorities,
        }[selector_type]
        if selector_value not in known:
            raise ProductLiveJourneyError(
                "mybee_live_profile.participant_selector_unknown",
                f"{line_name} participant selector does not resolve",
            )


def validate_profile_contract(
    *, schema_path: Path, example_path: Path, negative_path: Path
) -> dict[str, Any]:
    schema = _load_json_object(schema_path, max_bytes=262_144)
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    example = _load_json_object(example_path, max_bytes=262_144)
    negative = _load_json_object(negative_path, max_bytes=262_144)
    validator.validate(example)
    schema_version = str(example.get("schema_version") or "")
    if schema_version not in SUPPORTED_PROFILE_SCHEMA_VERSIONS:
        raise ProductLiveJourneyError(
            "mybee_live_profile.schema_version_unsupported",
            "profile contract example uses an unsupported schema version",
        )
    if not tuple(validator.iter_errors(negative)):
        raise ProductLiveJourneyError(
            "mybee_live_profile.negative_example_admitted",
            "secret-bearing negative profile unexpectedly satisfied the schema",
        )
    return {
        "schema_version": schema_version,
        "example_hash": semantic_sha256_hash_ref(example),
        "negative_example_rejected": True,
    }


class ProductLiveJourneyCheckpointStore:
    def __init__(
        self,
        root: Path,
        *,
        run_id: str,
        scenario_manifest_hash: str,
        stages: Sequence[str] = CANONICAL_STAGES,
        observed_at: str | None = None,
    ) -> None:
        self.root = root.expanduser().resolve()
        self.run_id = _identifier(run_id, "run_id")
        self.scenario_manifest_hash = _hash_ref(
            scenario_manifest_hash, "scenario_manifest_hash"
        )
        self.stages = tuple(stages)
        if self.stages != CANONICAL_STAGES:
            raise ProductLiveJourneyError(
                "mybee_live_checkpoint.stage_inventory_invalid",
                "checkpoint store requires the canonical TEST_MYBEE_001..008 order",
            )
        _secure_directory(self.root)
        self.run_directory = self.root / self.run_id
        _secure_directory(self.run_directory)
        self._lock_path = self.run_directory / ".checkpoint.lock"
        self._initialize_run(observed_at=observed_at)

    def begin_stage(
        self,
        stage_id: str,
        *,
        stage_semantics: Mapping[str, Any],
        tenant_id: str,
        actor_aliases: Sequence[str],
        observed_at: str | None = None,
    ) -> dict[str, Any]:
        stage = self._stage(stage_id)
        tenant = _tenant(tenant_id)
        actors = _aliases(actor_aliases)
        stage_hash = semantic_sha256_hash_ref(
            {
                "domain": "MYBEE-PRODUCT-LIVE-STAGE-V1",
                "stage_id": stage,
                "semantics": dict(stage_semantics),
            }
        )
        with self._locked():
            self._require_predecessors(stage)
            current = self._load_stage_unlocked(stage)
            if current is not None:
                self._require_same_stage(current, stage_hash, tenant, actors)
                if current["terminal_status"] == "PASSED":
                    return {**current, "replay": True}
                if current["terminal_status"] == "FAILED_TERMINAL":
                    raise ProductLiveJourneyError(
                        "mybee_live_checkpoint.terminal_stage",
                        "terminally failed stage cannot be restarted",
                    )
                if current["terminal_status"] == "RUNNING":
                    return {**current, "resumed": True}
                attempt = int(current["attempt"]) + 1
            else:
                attempt = 1
            receipt = {
                "schema_version": STAGE_RECEIPT_SCHEMA_VERSION,
                "journey_run_id": self.run_id,
                "scenario_manifest_hash": self.scenario_manifest_hash,
                "stage_id": stage,
                "stage_semantic_hash": stage_hash,
                "tenant_id": tenant,
                "actor_aliases": list(actors),
                "authoritative_resource_refs": {},
                "resource_versions": {},
                "authority_receipt_refs": {},
                "result_hashes": {},
                "evidence_manifest_ref": None,
                "attempt": attempt,
                "started_at": observed_at or _utc_now(),
                "completed_at": None,
                "terminal_status": "RUNNING",
                "secret_included": False,
                "contact_values_included": False,
            }
            self._write_stage_unlocked(stage, receipt)
            return receipt

    def complete_stage(
        self,
        stage_id: str,
        *,
        stage_semantic_hash: str,
        terminal_status: str,
        authoritative_resource_refs: Mapping[str, Any] | None = None,
        resource_versions: Mapping[str, Any] | None = None,
        authority_receipt_refs: Mapping[str, Any] | None = None,
        result_hashes: Mapping[str, Any] | None = None,
        evidence_manifest_ref: str | None = None,
        observed_at: str | None = None,
    ) -> dict[str, Any]:
        stage = self._stage(stage_id)
        stage_hash = _hash_ref(stage_semantic_hash, "stage_semantic_hash")
        if terminal_status not in TERMINAL_STAGE_STATUSES:
            raise ProductLiveJourneyError(
                "mybee_live_checkpoint.terminal_status_invalid",
                "stage completion requires an admitted terminal status",
            )
        bounded = {
            "authoritative_resource_refs": _bounded_receipt_map(
                authoritative_resource_refs or {}, "authoritative_resource_refs"
            ),
            "resource_versions": _bounded_receipt_map(
                resource_versions or {}, "resource_versions"
            ),
            "authority_receipt_refs": _bounded_receipt_map(
                authority_receipt_refs or {}, "authority_receipt_refs"
            ),
            "result_hashes": _bounded_receipt_map(result_hashes or {}, "result_hashes"),
        }
        evidence_ref = _evidence_ref(evidence_manifest_ref)
        with self._locked():
            current = self._load_stage_unlocked(stage)
            if current is None or current["terminal_status"] != "RUNNING":
                raise ProductLiveJourneyError(
                    "mybee_live_checkpoint.stage_not_running",
                    "only a RUNNING stage can be completed",
                )
            if current["stage_semantic_hash"] != stage_hash:
                raise ProductLiveJourneyError(
                    "mybee_live_checkpoint.stage_semantics_changed",
                    "stage semantic hash changed before completion",
                )
            receipt = {
                **current,
                **bounded,
                "evidence_manifest_ref": evidence_ref,
                "completed_at": observed_at or _utc_now(),
                "terminal_status": terminal_status,
            }
            self._write_stage_unlocked(stage, receipt)
            return receipt

    def load_stage(self, stage_id: str) -> dict[str, Any] | None:
        stage = self._stage(stage_id)
        with self._locked():
            return self._load_stage_unlocked(stage)

    def summary(self) -> dict[str, Any]:
        with self._locked():
            receipts = {
                stage: self._load_stage_unlocked(stage) for stage in self.stages
            }
        return {
            "schema_version": "mybee_product_live_journey_checkpoint_summary.v1",
            "journey_run_id": self.run_id,
            "scenario_manifest_hash": self.scenario_manifest_hash,
            "stages": {
                stage: None if receipt is None else receipt["terminal_status"]
                for stage, receipt in receipts.items()
            },
            "secret_included": False,
            "contact_values_included": False,
        }

    def _initialize_run(self, *, observed_at: str | None) -> None:
        with self._locked():
            path = self.run_directory / "run.json"
            if path.is_file():
                current = _load_json_object(path, max_bytes=65_536)
                if (
                    current.get("scenario_manifest_hash") != self.scenario_manifest_hash
                    or tuple(current.get("stage_ids") or ()) != self.stages
                ):
                    raise ProductLiveJourneyError(
                        "mybee_live_checkpoint.run_conflict",
                        "run identity already exists with different semantics",
                    )
                return
            _atomic_write_json(
                path,
                {
                    "schema_version": RUN_SCHEMA_VERSION,
                    "journey_run_id": self.run_id,
                    "scenario_manifest_hash": self.scenario_manifest_hash,
                    "stage_ids": list(self.stages),
                    "created_at": observed_at or _utc_now(),
                    "secret_included": False,
                    "contact_values_included": False,
                },
            )

    def _require_predecessors(self, stage_id: str) -> None:
        index = self.stages.index(stage_id)
        for predecessor in self.stages[:index]:
            receipt = self._load_stage_unlocked(predecessor)
            if receipt is None or receipt["terminal_status"] != "PASSED":
                raise ProductLiveJourneyError(
                    "mybee_live_checkpoint.predecessor_incomplete",
                    f"{stage_id} requires PASSED predecessor {predecessor}",
                )

    def _require_same_stage(
        self,
        current: Mapping[str, Any],
        stage_hash: str,
        tenant_id: str,
        actor_aliases: Sequence[str],
    ) -> None:
        if (
            current.get("stage_semantic_hash") != stage_hash
            or current.get("tenant_id") != tenant_id
            or tuple(current.get("actor_aliases") or ()) != tuple(actor_aliases)
        ):
            raise ProductLiveJourneyError(
                "mybee_live_checkpoint.stage_conflict",
                "stage identity already exists with different semantics",
            )

    def _stage(self, stage_id: str) -> str:
        if stage_id not in self.stages:
            raise ProductLiveJourneyError(
                "mybee_live_checkpoint.stage_invalid",
                "stage is outside TEST_MYBEE_001..008",
            )
        return stage_id

    def _stage_path(self, stage_id: str) -> Path:
        return self.run_directory / f"{stage_id}.json"

    def _load_stage_unlocked(self, stage_id: str) -> dict[str, Any] | None:
        path = self._stage_path(stage_id)
        if not path.is_file():
            return None
        return _load_json_object(path, max_bytes=65_536)

    def _write_stage_unlocked(self, stage_id: str, receipt: Mapping[str, Any]) -> None:
        _bounded_receipt_map(receipt, "receipt")
        _atomic_write_json(self._stage_path(stage_id), receipt)

    def _locked(self):
        return _FileLock(self._lock_path)


class _FileLock:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._stream = None

    def __enter__(self):
        self._stream = self._path.open("a+", encoding="utf-8")
        os.chmod(self._path, 0o600)
        fcntl.flock(self._stream.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, *_args):
        assert self._stream is not None
        fcntl.flock(self._stream.fileno(), fcntl.LOCK_UN)
        self._stream.close()
        return False


def _required_secure_file(environ: Mapping[str, str], name: str) -> Path:
    raw = str(environ.get(name) or "").strip()
    if not raw:
        raise ProductLiveJourneyError(
            "mybee_live_profile.protected_file_required",
            f"{name} must reference a protected file",
        )
    path = Path(raw).expanduser()
    if path.is_symlink() or not path.is_file():
        raise ProductLiveJourneyError(
            "mybee_live_profile.protected_file_invalid",
            f"{name} must reference a regular non-symlink file",
        )
    stat = path.stat()
    if stat.st_uid != os.getuid() or stat.st_mode & 0o077:
        raise ProductLiveJourneyError(
            "mybee_live_profile.protected_file_permissions",
            f"{name} must be owned by the current user and deny group/other access",
        )
    return path.resolve()


def _load_json_object(path: Path, *, max_bytes: int) -> dict[str, Any]:
    if path.stat().st_size > max_bytes:
        raise ProductLiveJourneyError(
            "mybee_live_profile.file_too_large", "JSON contract file is too large"
        )
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProductLiveJourneyError(
            "mybee_live_profile.json_invalid", "JSON contract file is invalid"
        ) from exc
    if not isinstance(value, dict):
        raise ProductLiveJourneyError(
            "mybee_live_profile.object_required", "JSON contract must be an object"
        )
    return value


def _require_alias_inventory(
    values: Sequence[Mapping[str, Any]], *, required: frozenset[str], kind: str
) -> None:
    aliases = [str(value.get("alias") or "") for value in values]
    if len(aliases) != len(set(aliases)):
        raise ProductLiveJourneyError(
            f"mybee_live_profile.{kind}_alias_duplicate",
            f"{kind} aliases must be unique",
        )
    missing = sorted(required - set(aliases))
    if missing:
        raise ProductLiveJourneyError(
            f"mybee_live_profile.{kind}_alias_missing",
            f"required {kind} aliases are missing: {','.join(missing)}",
        )


def _secure_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    stat = path.stat()
    if stat.st_uid != os.getuid() or stat.st_mode & 0o077:
        raise ProductLiveJourneyError(
            "mybee_live_checkpoint.directory_permissions",
            "checkpoint directories must be owner-only",
        )
    os.chmod(path, 0o700)


def _atomic_write_json(path: Path, value: Mapping[str, Any]) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    body = canonical_json(dict(value)) + "\n"
    try:
        with temporary.open("w", encoding="utf-8") as stream:
            os.chmod(temporary, 0o600)
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if temporary.exists():
            temporary.unlink()


def _bounded_receipt_map(value: Mapping[str, Any], path: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ProductLiveJourneyError(
            "mybee_live_checkpoint.receipt_invalid", f"{path} must be an object"
        )

    def visit(item: Any, item_path: str, depth: int) -> Any:
        if depth > 5:
            raise ProductLiveJourneyError(
                "mybee_live_checkpoint.receipt_too_deep",
                "checkpoint receipt nesting is too deep",
            )
        if item is None or isinstance(item, (str, int, bool)):
            return item
        if isinstance(item, Mapping):
            result = {}
            for key, child in item.items():
                normalized = str(key).lower().replace("-", "_")
                if normalized in {"secret_included", "contact_values_included"}:
                    if child is not False:
                        raise ProductLiveJourneyError(
                            "mybee_live_checkpoint.private_flag_invalid",
                            f"{item_path}.{key} must remain false",
                        )
                    result[str(key)] = False
                    continue
                if any(part in normalized for part in _FORBIDDEN_RECEIPT_KEY_PARTS):
                    raise ProductLiveJourneyError(
                        "mybee_live_checkpoint.private_field_forbidden",
                        f"private checkpoint field is forbidden at {item_path}.{key}",
                    )
                result[str(key)] = visit(child, f"{item_path}.{key}", depth + 1)
            return result
        if isinstance(item, (list, tuple)):
            return [
                visit(child, f"{item_path}[{index}]", depth + 1)
                for index, child in enumerate(item)
            ]
        raise ProductLiveJourneyError(
            "mybee_live_checkpoint.receipt_value_invalid",
            f"unsupported checkpoint value at {item_path}",
        )

    result = visit(value, path, 0)
    if len(canonical_json(result).encode("utf-8")) > 65_536:
        raise ProductLiveJourneyError(
            "mybee_live_checkpoint.receipt_too_large",
            "checkpoint receipt exceeds the bounded size",
        )
    return result


def _aliases(values: Sequence[str]) -> tuple[str, ...]:
    aliases = tuple(sorted(_identifier(value, "actor_alias") for value in values))
    if not aliases or len(aliases) != len(set(aliases)):
        raise ProductLiveJourneyError(
            "mybee_live_checkpoint.actor_aliases_invalid",
            "actor aliases must be non-empty and unique",
        )
    return aliases


def _identifier(value: str, field_name: str) -> str:
    if not isinstance(value, str) or _IDENTIFIER.fullmatch(value) is None:
        raise ProductLiveJourneyError(
            "mybee_live_checkpoint.identifier_invalid",
            f"{field_name} must be a bounded identifier",
        )
    return value


def _tenant(value: str) -> str:
    if not isinstance(value, str) or _TENANT_ID.fullmatch(value) is None:
        raise ProductLiveJourneyError(
            "mybee_live_checkpoint.tenant_invalid",
            "tenant_id must contain exactly four uppercase letters or digits",
        )
    return value


def _hash_ref(value: str, field_name: str) -> str:
    if (
        not isinstance(value, str)
        or re.fullmatch(r"sha256:[0-9a-f]{64}", value) is None
    ):
        raise ProductLiveJourneyError(
            "mybee_live_checkpoint.hash_invalid",
            f"{field_name} must be a lowercase SHA-256 hash reference",
        )
    return value


def _evidence_ref(value: str | None) -> str | None:
    if value is None:
        return None
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 512
        or value.startswith("/")
        or ".." in Path(value).parts
    ):
        raise ProductLiveJourneyError(
            "mybee_live_checkpoint.evidence_ref_invalid",
            "evidence manifest reference must be bounded and relative",
        )
    return value


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")
