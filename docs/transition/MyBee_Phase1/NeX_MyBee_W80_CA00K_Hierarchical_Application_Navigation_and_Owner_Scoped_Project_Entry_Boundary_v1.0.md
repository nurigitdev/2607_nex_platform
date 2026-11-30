# NeX MyBee W80-CA00K Hierarchical Application Navigation and Owner-Scoped Project Entry Boundary v1.0

**Status:** CLOSED / W80-CA00K.1-.5 COMPLETE / PROTECTED FULL GATE PASSED

**Predecessor:** W80-CA00J

**Boundary:** flat authenticated navigation -> hierarchical application
navigation -> electronic-approval regrouping -> owner-scoped Project entry ->
responsive and accessible protected acceptance

**Database migration:** None planned. Existing EOS Project,
`eos_project_member`, OA authorization, AE session, and Web route structures
remain authoritative. Implementation must stop for a storage decision if the
requested Project projection cannot be derived without duplicating membership
or authorization state.

## 1. Purpose

The authenticated AE Web shell currently renders every feature as one flat
left-navigation item. That structure was adequate while the product exposed a
small Chat/RAG surface, but it no longer scales after proposal, electronic
approval, approval inbox, voucher, document, artifact, operations, and Project
capabilities were added.

The immediate symptoms are:

1. proposal, electronic-approval document, and approval inbox appear as three
   unrelated primary items even though they belong to one user workflow;
2. Project has become a primary platform domain but has no first-class menu or
   owner-visible Project entry;
3. the current mobile bottom navigation cannot safely contain a growing or
   nested route inventory;
4. adding more flat links would make access control, active-route state,
   responsive behavior, and future PA-oriented expansion harder to reason
   about.

This amendment establishes a typed two-level navigation model and introduces a
read-only `My Projects` entry backed by authoritative EOS membership and OA
authorization. It does not introduce Project creation, membership mutation,
Project Agent management, or a second Project source of truth.

## 2. Source-Backed Current State

### 2.1 Reusable foundations

The repository already provides:

- an authentication-first AE Web shell and role-restricted operations view;
- stable routes for Workspace, approval inbox, proposal, electronic approval,
  voucher, documents, artifacts, and operations;
- a flat `primaryItems` shell model rendered from Lucide icons and `NavLink`;
- route admission through `projectApplicationShell` and `allowedViews`;
- an EOS-owned `eos_project` Project SoR;
- an EOS-owned `eos_project_member` membership SoR with active/inactive state;
- protected `PROJECT.PROJECT.LIST`, `PROJECT.PROJECT.GET`, and membership read
  operations;
- OA-backed `project:project:read` authorization;
- non-admin Project listing that joins the current subject's ACTIVE membership;
- Project Code, name, purpose, status, currency, dates, and lifecycle data that
  can support a bounded user-facing list;
- AE signed service trust and protected facade patterns used by proposal,
  voucher, approval, and electronic-approval views.

These foundations remain canonical and must be reused.

### 2.2 Confirmed gaps

The source audit confirms:

- navigation is a compile-time flat array with no group identity, child model,
  disclosure state, or parent active-state calculation;
- the shell schema exposes allowed route IDs but no hierarchical projection;
- the compact viewport renders all items in one fixed bottom row and therefore
  cannot admit nested or growing navigation safely;
- no authenticated `/projects` AE Web page or Project client port exists;
- no owner-safe AE Project facade exists; the Web would otherwise need to call
  an EOS internal route directly, which is forbidden;
- EOS `list_projects` filters normal users through ACTIVE membership, but an
  administrator scope currently broadens the query to all tenant Projects;
- the existing EOS list returns Project records but does not freeze an explicit
  `MEMBER_OF` projection contract for `My Projects`.

The last two points are important: an administrator must not silently receive
an all-tenant result on a page labeled `My Projects`. Administrative Project
search, if later required, is a separate explicitly authorized view.

## 3. Canonical Ownership

| Concern | Owner | Rule |
| --- | --- | --- |
| Navigation taxonomy and route identity | AE Web application shell | Versioned typed projection; labels do not grant authority |
| Route admission | AE Web shell/session policy | Existing authenticated and role-aware admission remains authoritative |
| Project business data | EOS | Sole Project and membership business SoR |
| Project authorization | OA decision through EOS | Fresh scope and membership checks; browser inference is forbidden |
| Owner-scoped Project facade | AE API | Forwards authenticated subject through signed service trust and returns a display-safe projection |
| Project presentation | AE Web | Read-only display; UUID is not the primary user identity |
| Project Agent runtime | AE Agent Registry/runtime | Not changed or exposed as Project business authority by this amendment |

The browser must not hold an EOS service token, query EOS PostgreSQL directly,
or derive Project access from cached labels, prior results, or Project Codes.

## 4. Canonical Navigation Taxonomy

### 4.1 Initial hierarchy

The authenticated shell adopts the following initial taxonomy:

| Level 1 | Level 2 | Route | Notes |
| --- | --- | --- | --- |
| Workspace | - | `/workspace` | Direct primary link and authenticated default |
| Project | My Projects | `/projects` | Current subject's ACTIVE memberships only |
| Electronic Approval | Proposals | `/proposals` | Existing amount-bearing proposal view |
| Electronic Approval | Electronic Approval Documents | `/electronic-approval` | Existing catalog and non-financial draft view |
| Electronic Approval | Approval Inbox | `/approvals` | Existing reviewer inbox |
| Accounting | Voucher Review | `/vouchers` | Existing accounting review view |
| Documents | Document Library | `/documents` | Existing upload/retrieval surface |
| Documents | Results | `/artifacts` | Existing artifact view |
| Operations | Operations/Diagnostics | `/operations` | Administrator/operator only |

The implementation may use the exact Korean display labels already admitted by
the product, but stable group IDs and route IDs are independent from translated
labels.

`Electronic Approval` is used as the first-level product name for this phase.
`Groupware` remains a possible future broader category for attendance, HR,
notices, facilities, and other collaboration domains and must not be implied by
the currently narrower implementation.

### 4.2 Stable route compatibility

Existing route paths remain unchanged. Bookmarks, deep links, tests, and
external links to `/approvals`, `/proposals`, `/electronic-approval`,
`/vouchers`, `/documents`, and `/artifacts` continue to work.

Only `/projects` is additive. A hierarchy changes navigation presentation, not
route authority or product semantics.

### 4.3 Visibility rules

- A child is visible only when its route is admitted for the current session.
- A group with no visible children is hidden.
- Operations remains hidden unless the current role projection permits it.
- Active child routes mark their parent group active and expanded.
- Direct navigation to an unauthorized child follows the existing protected
  redirect behavior.
- Group expansion state is presentation state, never an authorization input.
- Future children are not rendered as disabled placeholders before their
  product routes are implemented.

## 5. Hierarchical Shell Interaction

### 5.1 Desktop

On desktop, a group is a disclosure button with a familiar icon, label, and
chevron. The button exposes `aria-expanded` and controls a nested list. The
current route's group starts expanded; users may expand or collapse other
groups without changing routes.

The shell must avoid card-within-card presentation. Parent and child rows have
stable heights and indentation so selection, counts, long Korean labels, and
hover/focus states do not shift the layout.

### 5.2 Compact and mobile viewports

The current one-row fixed bottom navigation is retired for the authenticated
application once hierarchical navigation is active. Compact viewports use a
menu button in the top bar and an accessible navigation drawer containing the
same admitted hierarchy.

The drawer must:

- trap neither focus nor scrolling after close;
- close after successful child navigation;
- close on Escape and explicit close activation;
- restore focus to the menu button;
- preserve the current-route indication;
- avoid exposing internal route, service, or diagnostic data before
  authorization;
- leave the primary content and logout control reachable by keyboard.

Desktop and mobile consume one navigation projection. Duplicated route arrays
or viewport-specific authority rules are forbidden.

### 5.3 Accessibility and localization

- Parent groups use buttons, not links with fake URLs.
- Child destinations remain real links.
- Current child uses `aria-current="page"` through `NavLink` behavior.
- Focus, hover, active, and expanded states are visually distinct.
- Korean labels fit at supported viewport sizes without overlap or negative
  letter spacing.
- Icons use the installed Lucide library and remain supplementary to visible
  text labels.

## 6. Owner-Scoped Project Contract

### 6.1 Meaning of `My Projects`

`My Projects` means:

> Projects in the authenticated tenant for which the authenticated subject has
> an ACTIVE `eos_project_member` membership at query time.

This definition applies equally to normal users, operators, and administrators.
An administrative scope does not broaden this particular projection.

Project status and membership status are independent. An ACTIVE membership may
still expose a Project in ACTIVE, INACTIVE, CLOSING, or CLOSED state when the
business record remains authorized and visible. UI state must distinguish those
statuses rather than silently excluding historical Projects. Rejected or draft
applications that have not produced an admitted Project are not Project list
records under this amendment.

### 6.2 EOS query boundary

The existing Project and membership tables are reused. EOS introduces or
extends a protected read contract that enforces `MEMBER_OF` scope in the SQL
query for every caller, including administrators. AE-side filtering of an
already over-broad all-tenant response is forbidden.

The result is ordered deterministically by Project Code and supports bounded
pagination. Cross-tenant membership, inactive membership, malformed paging,
and stale authorization fail closed.

No new table or duplicated Project-membership projection is introduced.

### 6.3 AE protected facade

AE exposes an authenticated owner-facing facade, for example:

```text
GET /api/v1/projects?limit=50&offset=0
```

The facade:

1. obtains tenant and subject from the admitted session, not browser-supplied
   authority fields;
2. calls EOS with a signed service token and exact subject context;
3. requires the admitted Project read action;
4. projects only bounded display-safe fields;
5. maps authorization denial, inactive identity, unavailable dependency,
   malformed response, and pagination errors to typed safe failures;
6. never returns service tokens, raw OA decisions, hashes, database fields, or
   unrelated tenant Projects.

### 6.4 Display-safe Project shape

The initial list may expose:

- `project_code` as the primary user-facing identity;
- Project name;
- purpose type;
- lifecycle status;
- start and end dates when present;
- currency when useful to the Project summary;
- bounded membership role only when returned from the same authoritative
  membership join.

Internal Project UUID may remain as an opaque navigation key but is not shown
as the primary identifier. Project Code is never accepted as proof of access.

## 7. Initial Project User Experience

The `/projects` page is intentionally read-only and work-focused. It provides:

- a clear `My Projects` heading;
- deterministic loading, empty, unavailable, and authorization-denied states;
- searchable Project Code and name presentation when the admitted result set
  is large enough to require local filtering;
- status labels that preserve EOS lifecycle meaning;
- responsive list or table presentation without decorative nested cards;
- no create, edit, membership, lifecycle, PA-control, or P&L command that is
  not yet backed by an admitted product contract.

Future Project application, Project detail, Project P&L, membership management,
and PA operations may become additional children of the same first-level
Project group. They are outside this amendment and must be activated only after
their own protected routes are complete.

## 8. Security and Privacy Boundary

- Unauthenticated users continue to see only the login screen.
- Project enumeration is tenant and active-membership scoped in EOS.
- AE validates and bounds every EOS response before Web projection.
- The Web cannot request an arbitrary subject ID or tenant ID.
- Project UUID, Project Code, and membership role are identifiers, not
  authorization evidence.
- Administrative all-Project search is not multiplexed into `My Projects`.
- Parent-menu visibility does not prove child-route authorization.
- Error messages do not reveal hidden Project existence, OA decisions, service
  endpoints, database identity, or tokens.
- Navigation persistence, if used, stores only non-sensitive expanded group
  IDs; it never stores authority or Project payloads.

## 9. Compatibility and Retirement

- Existing paths and direct links remain compatible.
- Existing route-specific tests and Playwright locators should prefer stable
  accessible names over DOM nesting assumptions.
- The legacy flat `primaryItems` array is retired after the typed hierarchy is
  admitted; a second compatibility array must not remain as a parallel source.
- The fixed mobile bottom-row navigation is retired with the hierarchy and is
  not retained behind a production flag.
- Existing operations-role rules remain unchanged.
- No existing Project, membership, OA entitlement, Project Agent, proposal,
  approval, voucher, document, or artifact state is migrated.

## 10. Implementation Slices

### W80-CA00K.1: Navigation Taxonomy and Route Compatibility Contract

- Introduce one typed, versioned navigation projection with direct links,
  groups, and children.
- Add `/projects` to the authenticated route inventory.
- Preserve existing route paths, role filtering, redirects, and deep links.
- Prove every admitted route has exactly one navigation owner or an explicit
  hidden-route classification.

### W80-CA00K.2: Desktop Hierarchical Shell and Electronic-Approval Regrouping

- Implement accessible disclosure groups and parent active state.
- Move proposal, electronic-approval document, and approval inbox links under
  the Electronic Approval parent.
- Establish Project, Accounting, Documents, and role-guarded Operations groups
  without placeholder capabilities.
- Add keyboard, focus, localization, and visual-state tests.

### W80-CA00K.3: Responsive Navigation Drawer and Flat-Mobile Retirement

- Replace the fixed bottom-row navigation with a compact menu button and
  accessible drawer.
- Reuse the exact desktop navigation projection and visibility policy.
- Verify Escape, close, focus restoration, route transition, overflow, and
  supported viewport behavior.

**Checkpoint Gate:** after W80-CA00K.3, run shell, route, role, accessibility,
responsive layout, existing navigation, and authenticated-session regression.

### W80-CA00K.4: Owner-Scoped Project Facade and My Projects View

- Add the strict EOS `MEMBER_OF` Project projection without admin broadening.
- Add the signed AE facade and fail-closed client port.
- Implement the read-only `/projects` page with Project Code-first display.
- Verify active/inactive membership, Project lifecycle states, pagination,
  cross-tenant denial, dependency failure, and empty state.

### W80-CA00K.5: PostgreSQL, Playwright, and Repository Protected Closure

- Run actual EOS/OA/AE PostgreSQL owner-membership acceptance.
- Capture authenticated Playwright evidence for desktop hierarchy,
  Electronic Approval children, My Projects, role-hidden Operations, compact
  drawer, keyboard navigation, and direct-link compatibility.
- Verify restart, replay-safe reads, no over-broad admin result, no migration,
  and zero residue.
- Run the current Repository Full Gate and publish As-Built evidence.

Remote generation, embedding, and reranking providers are not required for
this amendment. Navigation and owner-scoped Project reads must remain fully
deterministic without model-provider availability.

**As-Built closure:** W80-CA00K.5 passed actual EOS/OA/AE PostgreSQL
acceptance, authenticated Playwright (`12` checks and `5` screenshots), Full
Web acceptance (`6` journeys, `71` checks, and `16` screenshots), and the
exact-head Repository Full Gate. The final evidence index is
[`mybee_phase1_w80_ca00k5_postgresql_playwright_repository_protected_closure.md`](../../slices/mybee_phase1_w80_ca00k5_postgresql_playwright_repository_protected_closure.md).

## 11. Acceptance Matrix

| Requirement | Acceptance |
| --- | --- |
| Single hierarchy | Desktop and mobile consume one versioned navigation projection |
| Electronic Approval grouping | Proposal, electronic-approval document, and approval inbox appear under one parent |
| Route compatibility | Existing direct URLs and authenticated redirects remain valid |
| Project first-level entry | Project is a primary group with an admitted `My Projects` child |
| Membership scope | Every returned Project has current subject ACTIVE membership, including for administrators |
| OA/EOS authority | Fresh Project read authorization and EOS membership query are required |
| Identifier presentation | Project Code is primary; UUID is opaque and not used as display identity |
| Mobile | Accessible drawer replaces the overflowing flat bottom row |
| Accessibility | Parent disclosure, child links, focus, current page, Escape, and keyboard flows pass |
| Security | Cross-tenant, inactive membership, hidden Operations, and direct unauthorized routes fail closed |
| Compatibility | Existing Workspace, proposal, approval, voucher, document, artifact, and operations regressions pass |
| Operations | PostgreSQL, authenticated Playwright, Repository Full Gate, and zero residue pass exact head |

## 12. Non-Goals

This amendment does not:

- create, update, approve, deactivate, close, or reopen Projects;
- add or remove Project members;
- expose all tenant Projects to administrators through `My Projects`;
- create, start, stop, or inspect Project Agents;
- implement Project detail, P&L, budget, document, or activity dashboards;
- add a second Project or membership table;
- use browser-side Project filtering as an authorization boundary;
- rename existing route paths solely for menu aesthetics;
- make the broader Groupware product claim;
- change proposal, approval, voucher, document, or accounting contracts.

## 13. Stop Conditions

Implementation must stop and request a decision when:

- owner-scoped Project results cannot be enforced before data leaves EOS;
- an administrator-only broad query would be reused for `My Projects`;
- a new Project/membership table or browser-held service credential appears
  necessary;
- route compatibility would require breaking existing bookmarks or protected
  acceptance;
- desktop and mobile would require separate authority or route inventories;
- a hidden parent or collapsed group could bypass child authorization;
- Project Agent state would be presented as Project business state without an
  admitted cross-service contract;
- the shell change causes inaccessible focus, overlapping text, or unusable
  compact navigation;
- protected PostgreSQL, Playwright, or Repository Full Gate falls below the
  exact-head baseline.

## 14. Closure Contract

W80-CA00K closes only when the repository can prove that:

1. the authenticated shell uses one typed two-level navigation projection;
2. existing route paths, protected redirects, and role policies remain
   compatible;
3. proposal, electronic-approval document, and approval inbox are grouped
   under one Electronic Approval parent;
4. Project is a first-level group with a read-only `My Projects` entry;
5. every Project in that entry is derived from the current subject's ACTIVE EOS
   membership under fresh OA authorization, including for administrators;
6. Project Code is the primary user-facing identity and UUID remains opaque;
7. compact viewports use an accessible drawer instead of a growing flat bottom
   row;
8. actual PostgreSQL, authenticated Playwright, accessibility, role isolation,
   route compatibility, zero residue, and the Repository Full Gate pass exact
   head.

These conditions are met at the W80-CA00K.5 exact-head protected baseline.
Project is admitted as a bounded first-class owner entry, and the flat
navigation is retired. Broader Project product surfaces remain outside this
amendment.
