# W80-CA00Q.2A Revision-Scoped Project Approval Case Persistence

## Objective

Close the storage and authority gap that previously allowed only one Project
approval case per application. A rejected application now keeps its terminal
approval and decision evidence while the same request identity advances to a
new corrected DRAFT revision and a distinct approval case.

## Product Boundary

- `eos_project_application` remains the stable aggregate and keeps one
  `project_request_code` across revisions.
- `eos_project_app_approval` owns a durable `approval_case_id` and
  `application_revision`. `(tenant_id, application_id,
  application_revision)` is unique.
- `eos_project_app_decision` is bound to the complete approval-case lineage by
  a composite foreign key. Decisions from different revisions cannot collide.
- Revision 1 keeps `approval_case_id == application_id` and the historical WC
  resume/work-item identity shape. Later revisions use deterministic UUIDv5
  case identities and revision-scoped WC targets.
- A rejected case is immutable terminal evidence. Correction appends a changed
  revision, returns the aggregate to clean DRAFT state, and never updates or
  deletes the rejected case.
- An unchanged rejected payload is denied. The correction must change the
  semantic request hash.
- Approval request and current-state APIs resolve the aggregate's current
  revision case. Historical rejection receipt replay resolves its original
  terminal case even after a later revision is approved.
- No new queue or table was introduced. No scenario, Tenant, Project count,
  ratio, or fixture value was added to product runtime code.

## Migration

Migration `2563_eos_project_application_revision_scoped_approval.sql`:

1. backfills the pre-existing single case as revision 1;
2. replaces approval and decision primary keys with case-scoped keys;
3. adds revision uniqueness and complete decision-to-case lineage enforcement;
4. permits only `REJECTED -> DRAFT` with an exactly incremented revision and
   cleared submission, decision, and approved-Project references;
5. preserves terminal approval and decision immutability.

Both a fresh full migration and an in-place `2562 -> 2563` upgrade were tested
against the actual `nex_eos_test` PostgreSQL database in isolated schemas. The
schemas were dropped and verified absent after each run.

## Verification

- Focused revision lifecycle and compatibility regression: PASS.
- Expanded EOS/AE Project application regression: `198 passed, 4 skipped`.
- Migration runner regression: `38 passed`.
- Actual PostgreSQL fresh lifecycle and upgrade smoke: `2 passed, 110
  deselected`.
- EOS Slice Gate: PASS, 6/6 commands, 302.747 seconds.
- EOS coverage: statement `96.79%`, branch `94.85%`.
- Ruff and `git diff --check`: PASS.
- Product residue audit for scenario/Tenant identifiers: PASS.

## Status

CLOSED on 2026-12-08. `W80-CA00Q.2` may now compose the installed Project
rejection, correction, resubmission, and final approval journey over one stable
request code, two immutable approval cases, and one resulting ACTIVE Project.
