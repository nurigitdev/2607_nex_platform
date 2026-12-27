# W80-CA00Z-A.9G Governed HR Product Entry

- Date: `2026-12-27`.
- Source entry: `2e81d0815a6165a41f7d14ec51b71e809dc23776`.
- Status: `SOURCE_AND_PROTECTED_POSTGRES_VERIFIED`.
- Installed acceptance and fresh Repository Full Gate: pending clean-source run.
- Parent A.9: open. Stage B: `BLOCK`. Commit approved; push prohibited.

## Implemented Boundary

Six typed AE commands converge on the existing HR calendar, schedule,
assignment, source, identity-mapping and operator-ingest stores. They resolve
fresh OA/EOS company/employee authority before mutation or replay. Input cannot
supply Tenant, actor, timezone or authority evidence. Administrative setup uses
an explicit hash-bound administrative reference, not a fabricated approval.
Existing device service-bound ingest remains distinct from operator import.

EOS owns typed HR catalog publication/activation and policy/template checks.
The new public day command checks current authority in EOS, then uses the
existing signed EOS-to-HR boundary. AE does not gain direct day-write scope.
Malformed owner responses are 502, never attributed to browser input.

`ATTENDANCE_ADMINISTRATOR` is explicitly selectable. Existing users, Tenant
administrators and attendance employee/manager/operator profiles receive no
implicit setup privilege. No new table, migration, queue or worker is added.
The current employee must be active; unavailable/revoked/incomplete authority,
cross-company selectors, altered replay and quarantined events fail closed.

## Immutable Release Reconciliation

Old versioned snapshots remain byte-identical. The active compatibility alias
uses the new `platform.ca00za9g.v1.lock.json` and reviewed semantic-delta receipt.
Registry path v14 (internal version 16), READ artifact admission v4, runtime
admission/activation v14, signed Skill checkpoint v13 and allocation activation
v8 are paired with new rollback locks. Existing 18 capabilities and NSL wheel
bytes are unchanged. Compose, OCI contexts and current-source audits use this
same set. Only two stale ownership-manifest digests change; classifications and
risk signals are unchanged. New `test_platform_*` cases already belong to the
serial-integration lane, not the owner/concurrent phase.

## Verification Before Commit

| Verification | Result |
|---|---|
| New public entry and DB-free orchestration | 62 PASS |
| Current builder/audit plus EOS response regressions | 79 PASS |
| Strict actual OA/WC/EOS/HR PostgreSQL + HR tests | 638 PASS, no skips |
| HR coverage | statement 98.95%, branch 97.85%; floors 98%/96% |
| READ admission and release integrity | PASS, eight unchanged operations, 18 capabilities |
| Exact-once full ownership inventory | PASS, 2111 files, missing/duplicate zero |

The broader release regression initially found two stale current-version audit
defaults (461 PASS, one protected skip, two FAIL). Both defaults were corrected
and the 79-case affected regression passed. This is not a complete Full Gate.

Protected PostgreSQL uses real owner tables and public AE component HTTP,
including eight concurrent first-calendar requests, one stored identity,
source/events, day replay, catalog activation, month close, reconnect and
authority revocation. Its mocked transport/authority clock are declared
component evidence, not signed installed acceptance.

The new opt-in installed runner reuses canonical Compose/schema isolation,
signed trust and browser login. It creates Tenant/foundation/organization/user
through public AE commands, then releases calendar/schedule/source, ingests
operator events, reconciles through EOS, activates a typed HR definition and
checks month close after restart. The only direct owner bootstrap is existing
Platform-root/invitation credential initialization. No business repository seed
is used. Screenshots assert real DOM and start at `001_`.

## Evidence And Remaining Gate

Local ignored evidence: `reports/quality/w80-ca00za9g-*` and
`reports/quality/parallel/w80-ca00za9g-inventory.json`. Preserve initial failure
logs. Separate strict HR coverage must not be combined to relabel the failed
parent R2 Full Gate.

Next: verified-source commit, complete ten-image OCI set and AE NSL bundle,
actual installed public commands/restart/residue, then a fresh canonical
two-lane `ca00i7` Full Gate with the unchanged 96%/94% floors. Record each final
result independently. This setup child does not grant the parent electronic
approval/effect/ACK-loss/DR acceptance or Stage-B admission.
