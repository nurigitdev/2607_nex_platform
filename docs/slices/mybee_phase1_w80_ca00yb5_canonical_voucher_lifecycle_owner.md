# W80-CA00Y-B.5 Canonical Voucher Lifecycle LIST/GET

## Status

- Slice: `W80-CA00Y-B.5`
- Status: `IMPLEMENTED_VERIFIED`
- Owners: `nex-eos` VoucherCandidate, scoped accounting approval, and Journal
- Remote provider required: no

## Product Boundary

- Existing preparer-owner `FINANCE.VOUCHER_PRE_SUBMISSION.*` routes and all
  Voucher WRITE behavior remain unchanged.
- Organization reads add canonical `FINANCE.VOUCHER.LIST/GET` projections and
  require fresh OA `finance:voucher:read` authority at query time.
- The canonical identity is the existing VoucherCandidate. A rejected revision,
  corrected revision, accounting approval case, and immutable PostedJournal are
  one lifecycle. No second Voucher row, table, process, queue, or mutation path
  was introduced.
- Accounting submission authority is the revision-scoped
  `eos_scoped_approval_case` with purpose `ACCOUNTING_POSTING`, subject prefix
  `eos.voucher-candidate:`, `requester_id`, `subject_revision`, and `created_at`.
  Candidate creation or update time is not historical submission authority.
- `DURING` requires accounting submission time to fall inside both the resource
  period and the preparer's immutable organization membership interval.
- Multiple correction and resubmission attempts are preserved in storage and
  reduced to the latest admitted Candidate revision only after temporal and
  authority checks.
- LIST emits the Voucher business number, lifecycle state, Project Code,
  recognition date, currency, balanced totals, submission decision time, and
  optional Journal business number. GET is independently authorized and adds
  canonical account lines and hash-only evidence/Journal lineage.
- Object references, credentials, internal Candidate and Journal UUIDs,
  approval case IDs, and storage metadata are excluded from responses.
- A signed cursor binds Tenant, actor, resource kind, normalized period/states,
  organization receipt, roster digest, and current OA revision.

## Lifecycle Projection

| Authoritative state | Canonical read state |
|---|---|
| accounting case `PENDING` | `SUBMITTED` |
| accounting case `APPROVED`, no Journal | `APPROVED` |
| accounting case `REJECTED` | `RETURNED_FOR_CORRECTION` |
| accounting case `CANCELLED/EXPIRED` | `WITHDRAWN` |
| matching immutable Journal exists | `POSTED` |

The Journal match is revision-scoped. A Journal for a different Candidate
revision cannot make the selected submission appear posted.

## Implementation

- `organization_voucher_owner.py`
  - set-based accounting-case, Candidate revision/line, Account, and Journal
    queries;
  - organization/submission temporal intersection;
  - revision-aware lifecycle de-duplication and privacy-safe LIST/GET projection.
- `business_voucher_api.py`
  - service-protected `/internal/v2/vouchers:temporal-list` and
    `/internal/v2/vouchers:temporal-get` routes;
  - no-store response boundary and typed selector/authority errors.
- `dependencies.py` and `app.py`
  - composition in the existing EOS API process using the shared Stage-B
    organization scope and resource cursor.
- Migration `2581` from `.4` already provides the shared
  `(tenant_id, purpose, requester_id, created_at, case_id)` index; `.5` adds no
  migration.

## Verification

- Focused owner, SQL repository, API, authority, temporal, cursor, privacy,
  malformed-lineage, scan-bound, and failure tests: `23 passed`.
- Focused owner coverage: `98%` combined statement/branch report.
- Existing organization Proposal and Voucher pre-submission compatibility
  regression: `60 passed`.
- Ruff on the new owner/API/test modules, compileall, and `git diff --check`:
  pass.
- Actual EOS/OA PostgreSQL and joint organization-read checkpoint remains
  scheduled after `.6`, as fixed by the parent plan.

## Checkpoint Decision

Canonical organization-scoped Voucher lifecycle reads are admitted. `.6` may
derive an organization-authorized Project set and reuse the existing P&L
period/privacy/watermark contracts without treating Voucher read authority as a
P&L grant.
