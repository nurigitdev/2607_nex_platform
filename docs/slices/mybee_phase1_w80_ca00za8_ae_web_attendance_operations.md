# W80-CA00Z-A.8 AE Web Self-Service And HR Operations

## Status

- Slice: `W80-CA00Z-A.8`
- Status: `CLOSED`
- Closed: `2026-12-22`

## Implementation

NeX-HR owns privacy-minimized employee, review-queue, and immutable period-close
history projections. Employee self-service returns only the authenticated
employee's latest daily revisions and conserved leave balances. It does not
return raw access events, entry/exit timestamps, leave reasons, authority
receipts, or payroll amounts.

The AE facade derives tenant and employee identity from the authenticated
browser session. The browser cannot select another employee. Review and close
history routes require a current HR attendance scope before AE calls NeX-HR.
Only the signed `nex-ae-api` service principal can call the internal projection
routes.

AE Web adds a two-level `근태` navigation group:

- `내 근태` is available to authenticated users;
- `근태 운영` is visible only with an admitted review/team/close/reopen scope.

Both views use bounded pagination, Korean `YYYY/MM/DD` presentation, responsive
tables, and explicit empty/error states. The operations view exposes unresolved
day diagnostics and immutable close/reopen history without raw evidence.

Actual close/reopen mutation is deliberately not driven from browser-supplied
roster data. A.7 requires an EOS-authoritative roster receipt and fresh OA
authority. Installed composition of those authorities remains an A.9 protected
acceptance item; the A.8 UI cannot weaken that fail-closed boundary.

No database migration, worker, queue, or owner-service process was added.
Canonical AE-to-HR, WC-to-HR, and EOS-to-HR service scopes were reconciled so
the installed release uses the same contracts exercised by focused tests.

## Verification

```text
ruff check: PASS
pytest A.2-A.8 focused: 44 passed
MyBee OpenAPI/platform-lock and canonical trust regression: 59 passed
AE Web TypeScript: PASS
AE Web attendance React tests: 5 passed
AE Web application navigation tests: PASS
AE Web production build: PASS
```

The existing non-blocking frontend bundle-size and module-directive warnings
remain unchanged. Actual PostgreSQL, Playwright, restart/replay, Compose/OCI,
backup/restore, cross-Tenant, and zero-residue evidence are owned by
`W80-CA00Z-A.9`.
