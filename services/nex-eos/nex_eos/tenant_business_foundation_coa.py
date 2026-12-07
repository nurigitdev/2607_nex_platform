from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy.orm import Session, sessionmaker

from .account_catalog import (
    AccountCatalogReleaseInput,
    CompanyAccountPolicyInput,
    PostingRuleReleaseInput,
    SqlAlchemyEosAccountCatalogRepository,
)
from .accounts import AccountInput
from .coa_operations import (
    CoaAdoptionCommand,
    CoaBindingCommand,
    CoaPublicationCommand,
    SqlAlchemyEosCoaOperationsRepository,
)
from .tenant_business_foundation_profile import TenantBusinessFoundationProfile
from .unified_coa import (
    CoaDefinitionReleaseInput,
    CoaEntryInput,
    SqlAlchemyEosUnifiedCoaRepository,
)


class TenantBusinessFoundationCoaError(RuntimeError):
    pass


def provision_approved_coa(
    *,
    session_factory: sessionmaker[Session],
    repository_root: Path,
    profile: TenantBusinessFoundationProfile,
    tenant_id: str,
    company_id: str,
    effective_from: date,
    requester_subject_id: str,
) -> dict[str, Any]:
    source = _source(profile)
    candidate = _load_candidate(repository_root, source)
    accounts = _accounts(candidate)
    release_id = _stable_id("global-coa-release", profile.profile_id)
    entries = _entry_inputs(release_id, accounts)
    unified = SqlAlchemyEosUnifiedCoaRepository(session_factory)
    existing = unified.get_release(definition_release_id=release_id)
    if existing is None:
        unified.create_draft_release(
            release=CoaDefinitionReleaseInput(
                definition_release_id=release_id,
                scope_type="GLOBAL",
                chart_profile=str(candidate["catalog_profile"]),
                release_version=str(candidate["suggested_catalog_version"]),
                effective_from=effective_from,
                source_reference=str(source["source_reference"]),
                source_hash=str(source["source_hash"]),
                approved_proof_ref=str(source["approval_proof_hash"]),
                content_hash=str(source["node_contract_hash"]),
                created_by=requester_subject_id,
            ),
            entries=entries,
        )
    else:
        _verify_release(existing, source, entries)
    operations = SqlAlchemyEosCoaOperationsRepository(session_factory)
    publication = CoaPublicationCommand(
        release_id,
        str(source["source_reference"]),
        str(source["source_hash"]),
        str(source["approval_proof_hash"]),
        str(source["node_contract_hash"]),
        requester_subject_id,
    )
    with session_factory.begin() as session:
        published = operations.publish_release(session, publication)

    catalog_release_id = _stable_id(
        "tenant-account-catalog", tenant_id, company_id, profile.profile_id
    )
    posting_rule_id = _stable_id(
        "tenant-posting-rule", tenant_id, company_id, profile.profile_id
    )
    catalog = SqlAlchemyEosAccountCatalogRepository(session_factory)
    catalog.create_catalog_release(
        AccountCatalogReleaseInput(
            tenant_id=tenant_id,
            release_id=catalog_release_id,
            source_reference=str(source["source_reference"]),
            source_version=str(source["catalog_version"]),
            source_hash=str(source["source_hash"]),
            effective_from=effective_from,
            published_by=requester_subject_id,
            approved_proof_ref=str(source["approval_proof_hash"]),
        )
    )
    catalog.create_posting_rule_release(
        PostingRuleReleaseInput(
            tenant_id=tenant_id,
            posting_rule_id=posting_rule_id,
            company_id=company_id,
            catalog_release_id=catalog_release_id,
            rule_code="MYBEE-KIFRS-NFI",
            rule_version=1,
            rule_hash=str(source["node_contract_hash"]),
            effective_date=effective_from,
            account_mapping_hash=str(source["dataset_hash"]),
            approved_proof_ref=str(source["approval_proof_hash"]),
        )
    )
    entry_by_code = {
        item.account_code: item.entry_id for item in entries if item.is_postable
    }
    bindings = []
    for row in accounts:
        if row.get("is_postable_leaf_if_admitted") is not True:
            continue
        code = str(row["account_code"])
        account_id = _stable_id("account", tenant_id, company_id, code)
        policy_id = _stable_id("account-policy", tenant_id, company_id, code)
        catalog.create_approved_account(
            account=AccountInput(
                tenant_id=tenant_id,
                account_id=account_id,
                account_code=code,
                name=str(row["canonical_name_ko"]),
                category=str(row["category"]),
                account_type=str(row["account_type"]),
                effective_from=effective_from,
            ),
            policy=CompanyAccountPolicyInput(
                tenant_id=tenant_id,
                policy_id=policy_id,
                company_id=company_id,
                account_id=account_id,
                catalog_release_id=catalog_release_id,
                posting_rule_id=posting_rule_id,
                is_postable_leaf=True,
                is_monetary=bool(row["is_monetary_default"]),
                statement_line_ref=_statement_line_ref(row),
                allowed_currencies=profile.supported_currencies,
                valid_from=effective_from,
                approved_proof_ref=str(source["approval_proof_hash"]),
            ),
        )
        bindings.append(
            CoaBindingCommand(
                binding_id=_stable_id(
                    "coa-binding", tenant_id, company_id, release_id, code
                ),
                entry_id=entry_by_code[code],
                account_id=account_id,
                approved_proof_ref=str(source["approval_proof_hash"]),
            )
        )
    adoption_id = _stable_id(
        "coa-adoption", tenant_id, company_id, release_id
    )
    with session_factory.begin() as session:
        operations.adopt_release(
            session,
            CoaAdoptionCommand(
                tenant_id=tenant_id,
                adoption_id=adoption_id,
                company_id=company_id,
                global_release_id=release_id,
                effective_from=effective_from,
                approved_proof_ref=str(source["approval_proof_hash"]),
                created_by=requester_subject_id,
                bindings=tuple(bindings),
            ),
        )
    return {
        "global_release_id": release_id,
        "global_release_status": published["status"],
        "catalog_release_id": catalog_release_id,
        "posting_rule_id": posting_rule_id,
        "adoption_id": adoption_id,
        "account_count": len(bindings),
        "entry_count": len(entries),
        "source_hash": source["source_hash"],
    }


def _source(profile: TenantBusinessFoundationProfile) -> Mapping[str, Any]:
    source = profile.source_admissions.get("coa")
    if not isinstance(source, Mapping):
        raise TenantBusinessFoundationCoaError("COA source admission is unavailable")
    return source


def _load_candidate(root: Path, source: Mapping[str, Any]) -> Mapping[str, Any]:
    relative = source.get("dataset_reference")
    if not isinstance(relative, str):
        raise TenantBusinessFoundationCoaError("COA dataset reference is invalid")
    path = (root.resolve() / relative).resolve()
    if root.resolve() not in path.parents:
        raise TenantBusinessFoundationCoaError("COA dataset escaped repository root")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TenantBusinessFoundationCoaError("COA dataset is unreadable") from exc
    if not isinstance(value, Mapping):
        raise TenantBusinessFoundationCoaError("COA dataset is not an object")
    if semantic_sha256_hash_ref(value) != source.get("dataset_hash"):
        raise TenantBusinessFoundationCoaError("COA dataset semantic hash drifted")
    return value


def _accounts(candidate: Mapping[str, Any]) -> tuple[Mapping[str, Any], ...]:
    values = candidate.get("accounts")
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise TenantBusinessFoundationCoaError("COA account list is invalid")
    rows = tuple(item for item in values if isinstance(item, Mapping))
    if len(rows) != len(values) or len(rows) != 166:
        raise TenantBusinessFoundationCoaError("COA account count drifted")
    return rows


def _entry_inputs(
    release_id: str, accounts: Sequence[Mapping[str, Any]]
) -> tuple[CoaEntryInput, ...]:
    ids = {
        str(row["account_code"]): _stable_id(
            "coa-entry", release_id, str(row["account_code"])
        )
        for row in accounts
    }
    return tuple(
        CoaEntryInput(
            entry_id=ids[str(row["account_code"])],
            account_code=str(row["account_code"]),
            semantic_key=str(row["standard_account_key"]),
            account_name=str(row["canonical_name_ko"]),
            hierarchy_level=int(row["hierarchy_level"]),
            category=str(row["category"]),
            account_type=str(row["account_type"]),
            normal_balance=str(row["normal_balance"]),
            is_contra=bool(row["is_contra"]),
            is_postable=bool(row["is_postable_leaf_if_admitted"]),
            is_monetary_default=bool(row["is_monetary_default"]),
            source_lineage=str(row["source_lineage"]),
            source_row_hash=semantic_sha256_hash_ref(row),
            parent_entry_id=(
                ids[str(row["parent_account_code"])]
                if row.get("parent_account_code") is not None
                else None
            ),
            reporting_mapping_status=str(row["reporting_mapping_status"]),
        )
        for row in accounts
    )


def _verify_release(
    existing: Mapping[str, Any],
    source: Mapping[str, Any],
    expected_entries: Sequence[CoaEntryInput],
) -> None:
    release = existing.get("release")
    entries = existing.get("entries")
    if not isinstance(release, Mapping) or not isinstance(entries, Sequence):
        raise TenantBusinessFoundationCoaError("COA release projection is invalid")
    expected = {
        "source_reference": source["source_reference"],
        "source_hash": source["source_hash"],
        "approved_proof_ref": source["approval_proof_hash"],
        "content_hash": source["node_contract_hash"],
    }
    if any(release.get(key) != value for key, value in expected.items()):
        raise TenantBusinessFoundationCoaError("COA release semantics conflict")
    expected_identity = {
        (entry.account_code, entry.semantic_key, entry.source_row_hash)
        for entry in expected_entries
    }
    actual_identity = {
        (str(entry["account_code"]), str(entry["semantic_key"]), str(entry["source_row_hash"]))
        for entry in entries
        if isinstance(entry, Mapping)
    }
    if actual_identity != expected_identity:
        raise TenantBusinessFoundationCoaError("COA release entries conflict")


def _statement_line_ref(row: Mapping[str, Any]) -> str:
    return f"{row['category']}.{row['account_type']}"


def _stable_id(*parts: str) -> str:
    return str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            "https://nex-platform.local/mybee/foundation/" + "/".join(parts),
        )
    )


__all__ = ["TenantBusinessFoundationCoaError", "provision_approved_coa"]
