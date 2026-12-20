# W80-CA00Y-B.3 Organization-Scoped Project LIST/GET

## Status

- Slice: `W80-CA00Y-B.3`
- Status: `IMPLEMENTED_VERIFIED`
- Owners: `nex-eos` Project temporal query and organization authority
- Remote provider required: no

## Product Boundary

- `PROJECT.PROJECT.LIST/GET` preserve the existing self-scoped owner contract
  and accept `LED_ORGANIZATION` only through the separately admitted
  organization selector.
- Browser, model, NSL, and API callers never supply trusted employee IDs or
  Project IDs. The organization scope service supplies a bounded set of
  authorized subjects and a hash-bound aggregate receipt.
- Candidate discovery is one set-based query over the admitted subject set.
  Authorization is the temporal intersection of organization membership,
  Project membership, Project lifecycle, and the requested Project selector.
- Current OA `project:project:read` authority is revalidated after organization
  scope resolution. Its revision must equal the revision in the organization
  receipt.
- Public results expose Project Code and safe aggregate member evidence only.
  Internal subject IDs and Project UUIDs are not returned.
- Pagination binds the temporal selector, organization selector, root
  organization, roster digest, current authority revision, and actor.
- Missing lifecycle evidence, no temporal intersection, revoked authority,
  drift, excessive scans, malformed selectors, and cross-scope detail access
  fail closed.
- Existing tables, queues, processes, and Project mutation paths are reused.
  No migration or business-state mutation was added.

## Implementation

- `organization_project_owner.py`
  - organization-scoped LIST/GET owner handler;
  - current-authority admission and stable cursor identity;
  - organization × Project membership × lifecycle temporal intersection;
  - safe aggregate projection and typed omission diagnostics.
- `project_membership_history.py`
  - bounded subject/Project matrix resolution in one history query.
- `project_temporal_query.py`
  - set-based candidate discovery and evidence service facade.
- `project_temporal_owner.py` and `project_temporal_api.py`
  - additive organization selector delegation while preserving self scope.
- `dependencies.py`
  - installed composition through the existing EOS process and OA authority
    source; no new worker or deployment unit.

## Verification

- Ruff focused check: pass for all changed product and test modules. The large
  package `__init__.py` retains its pre-existing global import-order debt and
  was not mechanically reformatted.
- Owner focused tests: `14 passed`.
- Temporal query and compatibility regression: `33 passed`.
- Owned `organization_project_owner.py` focused coverage:
  - statement: `96.15%`
  - branch: `83.33%`
- Actual PostgreSQL owner-handler acceptance is intentionally aggregated with
  proposal, Voucher, and P&L reads at the checkpoint after `.6`, so the same
  EOS/OA authority and temporal dataset is proved once without fixture drift.

## Deferred Installed Binding

`member_hint` is already a strict typed selector in the organization scope
contract. The installed OA identity candidate source is activated in `.8`
with the AE facade and IA clarification boundary. Until then, an installed
member-name hint fails closed rather than trusting a caller-provided subject
identifier.

## Checkpoint Decision

The organization-scoped Project owner boundary is admitted. `.4` may reuse the
same organization receipt and subject-set query pattern for proposal
submission-time ownership, but must apply its own `business:proposal:read`
authority and safe detail policy.
