# W80-CA00K.3 Responsive Navigation Drawer and Flat-Mobile Retirement

## Status

IMPLEMENTED / CHECKPOINT GATE PASSED

## Product Boundary

- Retired the fixed compact bottom-row navigation.
- Added a top-bar menu control and an accessible Radix navigation drawer.
- Reused the exact desktop navigation projection, visibility rules, group
  state, and route paths.
- Preserved login-only anonymous state, role-hidden Operations, and same-origin
  AE facade security.

## Implementation

- Added a responsive `matchMedia` boundary at `760px` without creating a
  viewport-specific route inventory.
- Added drawer focus containment, Escape close, explicit close, trigger focus
  restoration, and route-transition close behavior through the admitted design
  system Drawer.
- Kept current-parent expansion and nested link semantics inside the drawer.
- Added a compact navigation UX region so acceptance can verify the menu
  control before the drawer is opened.
- Removed the fixed bottom bar and its overflow-prone nested popup styling.

## Checkpoint Verification

- Focused shell React tests: `18 passed`.
- Full Web Node regression: `412 passed`.
- Full Web React regression: `40` files and `189` tests passed.
- TypeScript typecheck: passed.
- Production Vite build: passed.
- Modern security-boundary Playwright: `12/12` checks passed, `4` same-origin
  business requests, and no protected service request.
- Desktop and mobile UX acceptance profiles passed with no horizontal overflow.
- Existing non-blocking bundle-size and module-directive warnings remain
  unchanged.

The legacy pre-cutover authentication-shell browser runner still targets
retired DOM IDs and is not the canonical React-shell acceptance. The admitted
modern security-boundary Playwright runner is the Checkpoint evidence for this
Slice.

W80-CA00K.4 may now add the owner-scoped Project facade and read-only Project
view without changing shell or responsive-navigation authority.
