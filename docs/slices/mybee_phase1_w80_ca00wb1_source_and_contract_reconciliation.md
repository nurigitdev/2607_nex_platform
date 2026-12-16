# W80-CA00W-B.1 Source And Contract Reconciliation

**Status:** CLOSED

**Date:** 2026-12-16

## Scope

This Slice reconciles the installed EOS Project/P&L routes, Stage A temporal
evidence and OA decision, historical Project READ source provenance, the active
P&L Skill, and the current registry/activation truth before runtime changes.

It freezes the temporal selector, owner query, response, query/result hash,
cursor, privacy, and typed denial contracts. It adds no migration, NSL source,
runtime adapter, process, worker, queue, image, or remote-provider dependency.

## Source-Backed Findings

- EOS `PROJECT.PROJECT.GET` accepts an internal Project UUID and current
  authority only.
- EOS `PROJECT.PROJECT.LIST` uses the mutable active membership projection,
  offset pagination, and no temporal/status selector.
- EOS `FINANCE.PROJECT_PNL.GET` is installed and active but accepts one internal
  Project UUID, one accounting-period UUID, and optional projection version.
- `FINANCE.PROJECT_PNL.LIST` is absent from OpenAPI, source, NSL, and runtime
  activation.
- Stage A provides immutable membership range/point evidence and fresh OA
  `HISTORICAL_SELF` decisions for both `project:project:read` and
  `project:pnl:read`.
- Project GET/LIST `.ns` sources remain outside the platform repository. Their
  exact admitted revision, source hashes, and semantic hashes are preserved in
  the P8 admission evidence and are the only allowed recovery authority.
- Current P&L GET source and signed release hashes agree.
- Registry version 11 and activation v9 expose the same eleven capabilities;
  Project GET/LIST and P&L LIST are not active.

## Frozen Contract

The machine-readable authority is
`domains/mybee/config/project_history/w80_ca00wb_temporal_query_contract.v1.json`.
It defines:

- `CURRENT`, `AS_OF`, `DATE_RANGE`, `FISCAL_YEAR`, and `FISCAL_MONTH` modes;
- half-open time ranges and a maximum page size of 100;
- server-bound Tenant, Company, subject, timezone, internal UUID, evidence,
  and authorization receipt;
- Project overlap eligibility versus full-period P&L membership containment;
- Project Code as the public identity and an authority-bound opaque cursor;
- post-authorization/post-privacy result hashing;
- no denied total count, implicit P&L reconcile, current-state fallback, or WC
  read queue; and
- no migration unless `.2` proves existing lifecycle evidence cannot support a
  deterministic query.

## Verification

The source audit verifies exact migration heads, four operation states, P8
Project source admission, current P&L signed source, registry/activation
agreement, Stage A evidence and actions, selector bounds, privacy, cursor
identity, and unchanged runtime topology.

```text
mybee_w80_ca00wb1_source_contract_reconciliation=pass operations=4 eos_head=2577_eos_project_membership_history oa_head=2560_oa_administrative_session_authority issues=0
```

Focused tests also prove that source-provenance drift fails closed and that no
public caller can supply authority fields or trigger implicit reconciliation.

The ordinary AE Slice Gate passed without weakening its thresholds:

- tests: `7943 passed`, `58 skipped`;
- statement coverage: `96.40%` (threshold `95.00%`);
- branch coverage: `94.33%` (threshold `94.00%`);
- audit harness coverage: statement `100.00%`, branch `100.00%`;
- contract validation: 292 schemas, 325 examples, 262 negative examples, and
  10 OpenAPI documents;
- Golden Journey transition audit: PASS;
- demo/product dependency audit: PASS; and
- AE coverage ownership: PASS with no ownership conflicts.

## Decision

W80-CA00W-B.1 is closed. The four operation contracts remain owned by EOS,
historical authorization remains a fresh Stage A OA receipt, and no migration
or runtime change is admitted yet. `W80-CA00W-B.2` may implement the temporal
Project resolver and bounded candidate query against the existing immutable
history and lifecycle evidence.
