# W80-CA00K.5 PostgreSQL, Playwright, and Repository Protected Closure

## Status

CLOSED / EXACT-HEAD PROTECTED ACCEPTANCE PASSED

## Closed Boundary

- Desktop and compact AE Web surfaces consume one typed two-level navigation
  projection.
- Proposal, electronic-approval document, and approval inbox routes are grouped
  under Electronic Approval without changing their direct URLs.
- Compact viewports use the accessible navigation drawer; the retired flat
  bottom navigation is not retained as a second route inventory.
- Project is a first-level group and `My Projects` is a read-only owner-scoped
  entry.
- EOS applies `membership_scope=MEMBER_OF` before returning data and requires
  the current subject's ACTIVE Project membership even for administrators.
- AE derives tenant and subject from the authenticated browser session, calls
  EOS with signed service trust, validates the dependency response, and exposes
  only the bounded owner Project projection.
- Project Code is the primary display identity. Project UUID, approval
  evidence, authorization synchronization details, and internal request codes
  remain opaque.
- No database migration, Project mutation, membership mutation, Project Agent
  control, or remote model-provider dependency was added.

## Protected PostgreSQL Evidence

Actual test databases were used for the protected owner-membership boundary:

- EOS Project persistence: the owner and member each resolved the admitted
  Project, an administrator without membership received an empty result, and
  removing the member immediately removed the Project from `MEMBER_OF`.
- OA/EOS entitlement integration: fresh Project read authority and EOS
  membership scope passed against actual PostgreSQL (`1 passed`, `15
  deselected`).
- AE/OA authentication: the credential-login protected smoke passed against
  the actual OA and AE test databases.
- Cleanup assertions passed; no Slice-owned rows or credentials remained.

The reads are replay-safe and restart-independent because EOS remains the
Project and membership source of truth. The AE facade does not persist a second
Project projection.

## Authenticated Playwright Evidence

The W80-CA00K.5 Chromium smoke passed `12/12` checks and captured `5`
screenshots under `reports/mybee/w80-ca00k5-playwright/`:

1. `01-desktop-my-projects.png`
2. `02-desktop-electronic-approval-group.png`
3. `03-desktop-direct-link.png`
4. `04-mobile-project-drawer.png`
5. `05-mobile-my-projects.png`

The smoke proves two authenticated sessions, AE-facade-only browser traffic,
Project Code-first rendering, UUID opacity, three grouped Electronic Approval
children, employee Operations isolation, direct-link compatibility, compact
drawer rendering, Escape focus restoration, and drawer closure after route
navigation.

The exact-head Full Web acceptance also passed `6` journeys, `71` checks, and
`16` screenshots. The approval, document, artifact, and operations journeys
were aligned with the hierarchical menu by opening their admitted parent group
before selecting a child; no legacy flat-menu fallback was introduced.

## Repository Full Gate

The exact-head Repository Full Gate passed at revision
`7099b8c352a9e4bbb4d94abfedd1f1c924737e65` with run ID
`w80-ca00k5-7099b8c3`:

- Parallel Full Gate phase: `1,886` test files in `3689.359s`.
- Owner lanes: all `9/9` passed with `max_parallel=2`.
- Serial integration: `151` test files passed.
- Serial repository regression: `322` test files passed.
- Combined JUnit: `24,693` tests, `0` failures, and `0` errors.
- Repository statement coverage: `96.12%`.
- Repository branch coverage: `94.93%`.
- Product statement/branch coverage: `98.09%` / `96.49%`.
- Smoke/test-harness statement/branch coverage: `93.59%` / `91.64%`.
- Contract validation: `280` schemas, `322` examples, `260` negative
  examples, and `10` OpenAPI documents.
- Web Node regression: `414/414` passed.
- Web React regression: `42` files and `194` tests passed.
- Web typecheck, production build, and Full Web acceptance passed.

The first exact-head attempt exposed the newly admitted AE Project facade as a
missing loopback inventory entry. The inventory was derived from the current
source and reconciled from `56/35` to `57/36`. The next run reached Full Web
acceptance and exposed four journeys that still assumed flat navigation. Those
journeys now exercise the hierarchical parent-child contract, and the complete
Full Gate was rerun successfully.

Existing non-blocking Starlette/httpx deprecation and frontend build warnings
remain unchanged; no new blocking warning was introduced.

## Acceptance Matrix Reconciliation

| Requirement | Evidence |
| --- | --- |
| One navigation authority | Typed hierarchy tests and desktop/mobile Playwright |
| Electronic Approval grouping | Desktop screenshot and Full Web approval journey |
| Route compatibility | Direct-link screenshot and existing route regressions |
| Owner-scoped Project list | Actual EOS PostgreSQL owner/member/admin-outside cases |
| Fresh authority | OA/EOS protected PostgreSQL integration |
| Project Code-first identity | Desktop/mobile screenshots and UUID-opacity assertion |
| Compact accessibility | Drawer, Escape focus, route-close, and mobile screenshots |
| Role isolation | Employee Operations-hidden assertion and Full Web operations journey |
| Replay/restart/no duplicate SoR | Stateless AE facade and EOS authoritative reads |
| Zero residue | PostgreSQL cleanup assertions and exact-head Full Gate |

## Handoff

W80-CA00K is closed. Future Project detail, P&L, budget, document, activity, or
Project Agent views require their own admitted product contracts; they must not
broaden this owner-scoped list or infer authorization in the browser.
