# W80-CA00Z-A.9D Attendance And Capacity Product Closure

- Entry: C-C component/Checkpoint PASS at `ea7b58fb`.
- Status: `IN_PROGRESS`.
- No DGX, new process, queue or second authority/attendance store.
- Reuse authenticated EOS workforce/roster APIs (fresh OA inside EOS), HR
  calendar/schedule, approved effects, immutable day/close/capacity stores.
- Legacy hash-only receipt helpers remain explicit component compatibility,
  never an installed fallback. Public browser review remains `.9E`.
- Keep HR statement `98%` / branch `96%`. Storage-fit review precedes any
  additive migration. Do not edit historical immutable migrations/locks.

| Slice | Scope | State |
|---|---|---|
| `.9D.1` | Authenticated authority and runtime composition | CLOSED |
| `.9D.2` | Effective schedule and business-date resolution | CLOSED |
| `.9D.3` | Deterministic daily attendance | CLOSED |
| `.9D.4` | Approved effects and correction reconciliation | CLOSED |
| `.9D.5` | Employee-interval monthly capacity | CLOSED |
| `.9D.6` | Monthly close/reopen hardening | CLOSED |
| `.9D.7` | Actual PostgreSQL, strict HR Gate and closure | PENDING |

## Source/Storage Fit

Current production factories instantiate the same hash-only day/month engines
as component tests. They must instead expose an authenticated command boundary
that obtains owner evidence itself and composes those engines. Service-token
admission and user authority are separate checks. Identity headers are accepted
only from admitted AE/EOS calls; conflicting body identity/receipts are rejected.
Historical observation never restores current permission. Fresh denial is 403;
dependency failure is 503. Expiring authorization is excluded from stable day,
roster and operation business identity.

The current SQL evidence source uses calendar-midnight event windows and a
company-wide required-day map. Existing policy fields already express local
start/end, core time, breaks, overnight attribution and effective dates; use
them rather than adding tenant/scenario rules. Ambiguous/missing authority or
evidence must remain unresolved, not guessed absence/payroll/overtime approval.

Day revisions and close/capacity snapshots are already immutable. Reuse their
hash/lineage columns and transaction APIs, adding serialization and typed owner
bindings rather than a second queue/checkpoint schema. Approved corrections
must append evidence/revisions; never rewrite source events or prior closes.

## Verification Boundary

Each Slice runs focused/regression tests and the strict HR owner Gate. Final
protected checks use verified test-database identities and isolated schemas,
actual OA/EOS/HR (WC where approval effects are involved), concurrency/restart,
replay, revocation, cross-tenant rejection and zero schema residue. Unit/static
clients author inputs or isolate failure paths; they are not installed evidence.
No Compose/OCI, browser, Full Gate or Stage-B admission is claimed here.

## D.1 Result

Existing authenticated EOS client and day/month engines are composed by
`AuthenticatedAttendanceCommands`. Every command rechecks current owner
authority; caller receipt/roster/actor injection and conflicting tenant are
rejected. Stable business hashes exclude authorization expiry/observation
timestamps. All roster pages remain subject to the existing strict client.
Default HTTP routes require the authenticated composition; compatibility must
be explicitly enabled in component test state, never by a profile fallback.
No new table, queue or migration. Canonical HR OpenAPI documents service-bound
tenant/actor headers. Existing component tests explicitly identify compatibility.

Strict HR Gate: `420 passed`, no skips, `5/5` commands, `66.635s`, statement
`99.26%`, branch `98.56%`. Existing protected HR/entitlement cases use actual
OA/WC/EOS/HR test databases; this is not installed Compose/TLS evidence.
Receipts: `reports/quality/w80-ca00za9d1-gate.json` and
`reports/quality/w80-ca00za9d1.json`. Focused authority/API/legacy regressions:
`148 passed`. D.2-D.7 remain pending; C-C locks/NSL artifacts are unchanged.

## D.2 Result

The existing policy fields determine UTC observation windows from the local
business date, including START_DATE/END_DATE overnight attribution and core
time. Calendar/assignment/policy effective ranges and matching timezone are
mandatory. DST nonexistent/ambiguous boundaries fail closed. Required minutes
are bounded by both calendar and schedule; holiday capacity remains zero.
SQL now observes adjacent-date access evidence and validates the calendar's
release interval and policy's tenant/company, rather than splitting at midnight.
No assignment-overlap guard is relaxed; this Slice consumes already approved
non-overlapping assignments and does not invent retroactive schedule authority.

Strict HR Gate: `436 passed`, no skips, statement `99.27%`, branch `98.59%`.
Receipts: `reports/quality/w80-ca00za9d2-gate.json` and
`reports/quality/w80-ca00za9d2.json`. The 16 new window tests plus D.1 focused
tests pass (`44`). No migration or new storage is required.

## D.3 Result

Scheduled production math pairs IN/OUT chronologically, clips to the released
window and deducts only remaining unobserved break time. Adjacent shifts do not
become this day's capacity. Core-time late/early cases, conflicting sequences,
missing punches, work/leave overlap and unknown holiday work remain review
candidates, never automatic payroll/disciplinary decisions. Partial approved
leave shares the same regular-capacity budget. v2 evidence hashing appends new
revisions rather than selecting a v1 result for changed calculation semantics.
Authenticated commands cannot fall back to missing-window/foreign-timezone
component math. Prior component receipt behavior remains explicitly isolated.

Strict HR Gate: `463 passed`, no skips, `5/5`, `73.414s`, statement `99.30%`,
branch `98.39%`. Receipts: `reports/quality/w80-ca00za9d3-gate.json` and
`reports/quality/w80-ca00za9d3.json`. D.1/D.3 focused tests: `55 passed`.

## D.4 Result

Production SQL joins only v2 approved receipts and validates typed source,
scope, effect identity/hash and every immutable event field using existing
event-normalization helpers. Legacy v1 events remain stored but cannot confer
automatic daily attendance authority. Leave reservation is not a second USE.
Latest full-window approved corrections append a new day revision; tied
conflicting decisions, partial corrections and unknown minutes stay unresolved.
Onsite/offsite overlap is not blindly summed. Explicitly approved non-workday
corrections remain separate from regular Project capacity; raw access alone
cannot authorize overtime. Existing effect/receipt/ledger tables are reused.
No new leave-cancellation/refund policy or payroll fact is synthesized.

Strict HR Gate: `485 passed`, no skips, `5/5`, `72.832s`, statement `99.31%`,
branch `98.61%`. Receipts: `reports/quality/w80-ca00za9d4-gate.json` and
`reports/quality/w80-ca00za9d4.json`. D.3/D.4 focused regression: `49 passed`.

## D.5 Result

Monthly evidence batches released calendar days, employee schedule assignments
and latest day revisions. Effective roster intervals are unioned per work
window, not summed per organization. Join/leave/transfer, holidays, part-time
policy bounds and day-source mismatch are checked per employee. Missing calendar,
schedule, history or elapsed overnight observation blocks authoritative close.
Partial employee work windows stay unresolved rather than receiving invented
full-day capacity or payroll proration. Midnight buffers in owner queries prove
cross-date shifts; stable business binding clips to actual work windows and
excludes fresh observation/authorization timestamps. No new storage/migration.

Strict HR Gate: `504 passed`, no skips, `5/5`, `82.212s`, statement `99.34%`,
branch `98.71%`. Receipts: `reports/quality/w80-ca00za9d5-gate.json` and
`reports/quality/w80-ca00za9d5.json`. One initial test-only missing import was
corrected before this fresh full Gate; its failed Gate receipt remains separate.
Product logic contains no fixed company, employee set, calendar or allocation.

## D.6 Result

Installed period commands are strict typed inputs. Close requires the exact
owner-derived preview hash; reopen requires the latest close ID and a reason.
The server derives policy binding, not caller receipts or policy hashes. Day
reconciliation and monthly close share a tenant/company/month PostgreSQL
transaction advisory lock; source collection and writes use that same session.
Fresh authority is checked again after acquiring the lock. Closed periods reject
new daily revisions until explicit reopen. Atomic close/snapshot persistence,
ACK-loss replay, stale-preview rejection and latest-close confirmation preserve
immutable history. Replaying an earlier close does not reactivate reopened
capacity. No new table, queue or migration is needed.

Strict HR Gate: `520 passed`, no skips, `5/5`, `71.368s`, statement `99.34%`,
branch `98.49%`. Receipts: `reports/quality/w80-ca00za9d6-gate.json` and
`reports/quality/w80-ca00za9d6.json`. D.1/D.6 focused regression: `50 passed`.
Legacy component compatibility is explicit only. AE/Web preview confirmation
and review composition remain `.9E`; old caller-receipt inputs fail closed at
the authenticated HR boundary rather than silently bypassing admission.
