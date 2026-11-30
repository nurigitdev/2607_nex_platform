# W80-CA00K.2 Desktop Hierarchical Shell and Electronic-Approval Regrouping

## Status

IMPLEMENTED / WEB SLICE GATE PASSED

## Product Boundary

- Replaced the flat desktop menu renderer with the admitted W80-CA00K.1
  navigation projection.
- Grouped proposals, electronic-approval documents, and approval inbox under
  Electronic Approval.
- Added Project, Accounting, Documents, and role-filtered Operations groups.
- Preserved all child route paths and existing authorization behavior.
- Parent active state is derived from the current URL and admitted child, not
  from label text or local authority inference.

## Implementation

- Added accessible disclosure buttons with `aria-expanded` and
  `aria-controls`.
- Added automatic current-parent expansion and retained user-controlled
  expansion state.
- Added stable Lucide icons for parent controls and child links.
- Added keyboard focus, hover, active, nested-label, and reduced-motion-token
  compatible styling.
- Connected `ApplicationShell` to the current router location so active parent
  and child state cannot drift from the page route.
- Added no API, database, or remote-provider dependency.

## Verification

- Focused shell React tests: `17 passed`.
- Full Web React regression: `40` files and `188` tests passed.
- TypeScript typecheck: passed.
- Production Vite build: passed.
- Existing non-blocking bundle-size and module-directive warnings remain
  unchanged.

W80-CA00K.3 may now replace the compact fixed-bottom compatibility layout with
an accessible drawer while reusing this exact projection and group component.
