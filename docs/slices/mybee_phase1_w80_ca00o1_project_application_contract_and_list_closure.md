# W80-CA00O.1 Project Application Contract and List Closure

## Status

Implemented and admitted.

## Source Findings

- EOS already persisted applicant, Project owner, Project Manager, and the
  exact initial-member set in immutable Project application revisions.
- The runtime API accepted those fields, but the EOS OpenAPI create/revise
  schemas did not declare them.
- EOS exposed create, get, revise, submit, and request-approval operations but
  did not expose an applicant-owned list operation.
- Existing Project application tables and indexes are sufficient; no database
  migration was added.

## Implementation

- Added canonical `PROJECT.APPLICATION.LIST` to the shared operation registry.
- Added an EOS applicant-scoped list repository/service/API operation.
- Fixed stable request-code-descending cursor pagination with a bounded
  `1..100` limit and optional DRAFT/SUBMITTED/APPROVED/REJECTED filter.
- Kept Tenant and applicant identity server-derived from signed service trust
  and fresh OA authorization.
- Aligned the OpenAPI create/revise commands with
  `project_owner_subject_id`, `project_manager_subject_id`, and bounded
  `initial_members`.
- Added typed Project application list/projection schemas and exported the new
  operation from `nex_eos`.

## Verification

- Focused Project application regression: `11 passed`, `1 skipped` protected
  PostgreSQL test.
- EOS Slice inventory: `2753 passed`, `78 skipped` protected tests.
- EOS statement coverage: `96.60%` (`95.00%` threshold).
- EOS branch coverage: `94.50%` (`94.00%` threshold).
- Contract validation: pass, `281` schemas, `322` examples, `260` negative
  examples, `10` OpenAPI documents.
- Golden Journey transition audit: pass.
- Product dependency audit: pass.
- `git diff --check`: pass.

The first Slice Gate run completed the test and coverage phases but exposed an
unquoted comma in one OpenAPI response description. The description was quoted,
contract validation was rerun successfully, and the focused branch tests were
expanded for empty pages, malformed cursors, and persistence unavailability.

