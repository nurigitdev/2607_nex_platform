# W80-CA00Y-B.4 Organization-Scoped Proposal LIST/GET

## Status

- Slice: `W80-CA00Y-B.4`
- Status: `IMPLEMENTED_VERIFIED`
- Owners: `nex-eos` BusinessProposal and scoped approval authority
- Remote provider required: no

## Source Reconciliation

The `.1` frozen contract named the proposal approval-case subject prefix as
`eos.business-proposal:`. Source inspection proved that the authoritative
`eos_scoped_approval_case.subject_ref` emitted by the installed proposal
lifecycle is `mybee.business-proposal:{proposal_id}:revision:{revision}`.
Changing the runtime prefix would invalidate historical approval and replay
lineage. The contract and its regression expectation were therefore corrected
to the source-backed `mybee.business-proposal:` identity before this handler
was activated.

## Product Boundary

- Existing requester-owner proposal routes and all proposal WRITE behavior are
  unchanged.
- Organization reads use the `.2` aggregate organization receipt and require a
  fresh OA `business:proposal:read` action at query time.
- Submission authority is the revision-scoped `DOCUMENT_SIGNOFF` approval case
  `created_at`, requester, subject reference, revision, and case hash. Mutable
  proposal aggregate timestamps are not historical authority.
- `CURRENT` uses the current admitted roster and a separately bounded resource
  period. `AS_OF` admits submissions no later than the observation instant.
  `DURING` requires the submission instant to fall inside the requester's
  immutable organization membership interval and resource period.
- Multiple rejected/resubmitted approval cases are reduced to one canonical
  proposal result using the latest admitted revision. No submission attempt is
  overwritten.
- LIST emits bounded business summaries. GET is independently authorized and
  emits safe content plus attachment count/hash only; object references,
  credentials, internal proposal UUIDs, requester subject IDs, approval case
  IDs, and roster rows are excluded.
- A signed cursor binds Tenant, actor, resource kind, period/states,
  organization receipt, roster digest, and current OA revision.
- No new process, queue, table, or mutation path was introduced.

## Implementation

- `organization_proposal_owner.py`
  - set-based approval-case and proposal revision repository queries;
  - temporal organization/submission intersection;
  - canonical revision de-duplication and safe LIST/GET projections.
- `organization_resource_cursor.py`
  - reusable opaque HMAC cursor for organization-scoped business resources.
- `business_proposal_api.py`
  - service-protected temporal LIST/GET routes with no-store responses.
- `2581_eos_scoped_approval_requester_time.sql`
  - additive `(tenant_id, purpose, requester_id, created_at, case_id)` index.
- `dependencies.py` and `app.py`
  - composition in the existing EOS API process using the shared organization
    scope service and existing OA source.

## Verification

- Focused owner, repository, API, cursor, authority, temporal, privacy, replay,
  malformed-input, and migration tests: `20 passed`.
- Proposal owner focused coverage: statement `95.34%`, branch `93.06%`.
- Shared organization resource cursor focused coverage: statement `92.86%`,
  branch `78.57%`; uncovered branches are defensive malformed-envelope forms
  covered again by the repository-wide gate.
- Existing proposal product API and organization Project compatibility
  regression: pass.
- Ruff and `git diff --check`: pass for changed modules.
- Actual PostgreSQL migration and joint EOS/OA owner-handler acceptance are
  executed at the planned checkpoint after `.6`.

## Checkpoint Decision

Organization-scoped proposal discovery and detail are admitted. `.5` may reuse
the shared resource cursor and approval-case submission-time pattern, but must
define one canonical Voucher lifecycle identity across pre-submission,
candidate, accounting approval, Posting, and Journal without duplicating a
business Voucher row.
