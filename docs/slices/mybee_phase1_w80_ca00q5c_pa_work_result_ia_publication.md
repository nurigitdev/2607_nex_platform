# W80-CA00Q.5C PA WorkResult Success Semantics and IA Result Publication Alignment

## Status

- State: CLOSED
- Date: 2026-12-09
- Database migration: none
- New table or queue: none
- Remote provider: required only for the parent Q5 installed journey

## Corrective Finding

The Q5B installed run completed the reviewed proposal, spend evidence,
revision-scoped accounting correction, approval, NSL WRITE, and immutable
Journal Posting. The owner Workspace still remained without a terminal result
because the delegated PA execution had failed its first D12 step with
`ae.nsl_eos_project_work_code.rejected`. That failure correctly produced a WC
WorkResult with technical outcome `FAILED`, and the IA publisher correctly
rejected it with `ae.workspace_result_lineage_invalid/RESULT_STATUS`.

The rejection was not a reason to weaken result publication. The stateful Q2
Project journey had omitted the signed D12 WorkCodeSet activation that the
earlier installed O.8/M10 journey performed after Project authority and PA
synchronization. Q3-Q5 therefore consumed a Project that was ACTIVE and
downstream-ready for OA/PA handoff but lacked the Project-specific D12
business-readiness authority required by the deterministic D12/D04 PA plan.

## Product Alignment

1. The signed D12 activation and replay flow is extracted into
   `mybee_project_business_readiness_activation.py`. It contains no Tenant,
   Project, actor, amount, account, or scenario fixture value.
2. Both the historical M10 installed acceptance and the current Q2 stateful
   Project journey use this common operation boundary.
3. Q2 resolves the exact ACTIVE Project authority from EOS, waits for its
   synchronized PA binding, activates the immutable required D12 WorkCodeSet,
   verifies exact replay and `business-readiness`, and records the authority
   hashes in its checkpoint before any downstream extension runs.
4. Q2 PostgreSQL evidence now requires exactly one approved Project WorkCodeSet
   and preserves it through restart/replay.
5. Q5 continues to require one `SUCCEEDED` AgentResult for the exact
   `interaction_id`. FAILED or PARTIAL lineage is not promoted, rewritten, or
   silently published.
6. WC WorkResult outcome mapping and IA Workspace result lineage validation are
   unchanged. A genuine PA step failure remains terminal and fail closed.

## Installed Project Authority Reconciliation

The first exact-head installed replay correctly denied D12 WorkCodeSet
activation because the selected Project Manager had the Project `MANAGER`
entitlement but not the separate tenant-level
`project:work-code:approve` capability. The denial confirms that EOS continues
to require both fresh OA dimensions.

The product-grade Q2 prerequisite now uses the existing Tenant Administration
Role/Group APIs to bind the canonical Project Manager capability to the
profile-selected PM before Project submission. It verifies effective authority
and proves that a distinct Project owner does not inherit the capability. No
tenant, employee, Project, or scenario identity is embedded in product code;
the Project grant is still created only by the approved Project handoff.

## Verification

- focused Q2/Q5/M10 and WorkResult/Workspace result regression: `80 passed`
- focused initial contract regression: `32 passed`
- Python compile, Ruff (excluding the pre-existing non-executable shebang
  policy on the M10 runner), and `git diff --check`: PASS
- AE Slice Gate: `7513 passed`, `57 skipped`
- AE statement coverage: `96.38%` (threshold `95.00%`)
- AE branch coverage: `94.40%` (threshold `94.00%`)
- coverage evidence:
  `reports/quality/w80-ca00q5c-ae-slice-gate.json`

## Acceptance Criteria

The exact-head canonical installed Q5 journey must prove:

1. D12 and D04 PA steps both reach `SUCCEEDED`;
2. PA AgentResult maps to a WC WorkResult with technical outcome `SUCCEEDED`;
3. the IA execution resumes and publishes exactly one owner-scoped terminal
   result;
4. immutable Journal and result lineage share the approved Project Code;
5. restart/replay does not duplicate the WorkCodeSet, AgentResult, Workspace
   delivery, VoucherCandidate, or Journal;
6. all isolated PostgreSQL schemas and canonical containers return to zero
   residue.

## Protected Installed Acceptance

The exact-head acceptance closed on source revision
`a205575080a73108eac31b722d85fa3d495ee925`.

- canonical release set: 9 images, release digest
  `sha256:3b6e2f29d0a982b4c769065cfc82d874161fe77657c8b973962d4008ed9009d8`;
- AE product runtime image:
  `sha256:5a66e31d2d33685cf2bd66e2024ca9d3058ad820b32d6ae376cc206bfa41a3da`;
- actual PostgreSQL, canonical Compose, OpenBao, RustFS, signed trust,
  Playwright, and remote `Qwen3.8-Flash-Next` generation: PASS;
- D12 business-readiness activation and exact replay: PASS;
- VoucherCandidate: one POSTED candidate with three immutable revisions;
- accounting cases: one immutable rejected case and one approved case;
- evidence: two immutable spend-evidence rows, with historical snapshot
  preservation and a changed latest evidence hash;
- PA/IA result boundary: exactly one `SUCCEEDED` AgentResult and
  `ia_result_published=true`;
- Journal: one immutable posted Journal linked to the latest Candidate revision
  and approved Project Code;
- restart/replay: candidate, revisions, evidence, Journal, and checkpoint were
  stable and the checkpoint replay was exact;
- retained Q5 browser evidence: 13 ordered captures through terminal result;
- cleanup: `zero_residue=true`.

The first denied run and the successful replay together prove that missing PM
capability fails closed, while the admitted PM capability plus Project
entitlement permits only the exact Project operation. WC and IA result
semantics were not relaxed.

