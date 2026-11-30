# W80-CA00K.1 Navigation Taxonomy and Route Compatibility Contract

## Status

IMPLEMENTED / WEB SLICE GATE PASSED

## Product Boundary

- Added one versioned authenticated navigation tree for direct links, groups,
  and child routes.
- Added the protected `/projects` route without changing any existing URL.
- Assigned every authenticated view exactly one visible navigation owner or an
  explicit hidden-route owner.
- Classified upload and retrieval as hidden routes owned by the Documents
  group rather than adding duplicate menu entries.
- Preserved the existing operations role policy and authentication-first
  redirect behavior.

## Implementation

- Promoted the shell schema to `ae_web_application_shell.w80_ca00k.v1`.
- Added `ae_web_navigation.w80_ca00k.v1` with Workspace, Project, Electronic
  Approval, Accounting, Documents, and Operations ownership.
- Added fail-fast navigation contract validation for duplicate, missing,
  hidden-and-visible, and unknown route ownership.
- Projected the admitted tree through the TypeScript shell adapter with stable
  paths.
- Added a temporary compatible flat `My Projects` link and placeholder route;
  W80-CA00K.2 replaces flat rendering with the admitted hierarchy.
- Added no database, API, service, or remote-provider dependency.

## Verification

- Navigation contract Node tests: `6 passed`.
- Focused React tests: `2` files and `17` tests passed.
- Full Web Node regression: `412 passed`.
- Full Web React regression: `40` files and `186` tests passed.
- TypeScript typecheck: passed.
- `git diff --check`: passed.

W80-CA00K.2 may now render the admitted tree without re-authoring route lists or
role rules.
