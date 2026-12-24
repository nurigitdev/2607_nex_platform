# W80-CA00Z-A.9C Terminal HR Effect Delivery

## Entry And Storage-Fit Decision

- Date: `2026-12-24`
- Status: `CLOSED_COMPONENT_AND_CHECKPOINT`
- Parent A.9 and Stage-B admission remain open/blocked.
- Reuse EOS coordinator, signoff, outbox publisher and HR receipt/ledger/
  exception/schedule stores. No new table, queue or process.

Current closure: [A.9C-C HR owner and immutable contract reconciliation](mybee_phase1_w80_ca00za9c_c_hr_owner_contract_reconciliation.md).
The two-lane Checkpoint at `ea7b58fb` passes all ten owner lanes, three post-owner
lanes and six closure commands: `26692 passed`, `247` opt-in skips, statement
`97.85%` / branch `95.97%`. Strict HR actual-PostgreSQL acceptance passes `395`
tests without skips at `99.17%` / `98.33%`; the prior complete EOS Gate passes at
`96.73%` / `94.11%`. Immutable old locks and signed Skill bytes are preserved.
This closes `.9C` at component/Checkpoint level and admits `.9D`, not installed
acceptance or Stage B. Parent A.9 remains open. Results below and the previous
[EOS hardening/failed Checkpoint record](mybee_phase1_w80_ca00za9c_eos_coverage_and_checkpoint.md)
are preserved dated attempts, not current claims that the manual entitlement API
or Checkpoint PASS is absent.

## Historical Entry Evidence

Subsequent [A.9C-A contract and HR hardening](mybee_phase1_w80_ca00za9c_a_hr_coverage_hardening.md)
on `2026-12-24` resolves the HR coverage deficit at statement `98.87%` / branch
`97.61%` with the full PostgreSQL-enabled HR owner Gate (`335 passed`, no skips).
It defines the separate entitlement contract but does not implement/activate it.
The original results below remain dated A.9C evidence; EOS branch coverage and
entitlement implementation still block C closure and its Checkpoint.

Subsequent [A.9C-B manual entitlement implementation](mybee_phase1_w80_ca00za9c_b_entitlement_api.md)
resolves issuance/adjustment and positive leave consumption for the explicitly
authorized manual HR source. Actual OA/WC/EOS/HR PostgreSQL verifies conservation,
revocation, concurrency and replay; the HR Gate passes at `99.17%` statement /
`98.33%` branch. Automated policy/import sources remain unadmitted. Earlier
entitlement blockers below are historical for that manual path; EOS branch
coverage and the planned Checkpoint remain required before C closure.

Source inspection found that `execute_in_session()` can store the complete
immutable typed authority in the child operation's existing `result_json`.
Its one-outbox-per-operation replay contract is retained. Outbox references
contain no document body, reason, quantity or private attendance content.

Additive migrations are necessary and admitted by A.9A's storage-fit rule:

1. EOS existing outbox: durable next-attempt/error/blocked state and immutable
   HR event/committed-child protection; no rewriting legacy business facts.
2. HR existing receipt: versioned source authority JSON and event/effect binding,
   with tenant/effect uniqueness and immutable legacy rows preserved as v1.

The v2 handler is explicit, versioned and definition-digest-bound. It accepts
typed requests for the four existing HR operations, derives employee/company
from owner repositories and never accepts a user-supplied ledger event kind.
Ordinary leave produces a frozen reservation/use plan per date, never CREDIT or
ADJUST. Reservation becomes effective at the earlier of approval/leave date;
USE becomes effective on the leave date. As-of balances filter effective dates,
and admission checks conservation at every ledger boundary, including future
events. Opening balances/manual entitlement issuance remain separate HR
authority, not something a leave applicant can grant themselves. The current
installed consumer cannot yet admit a positive leave deduction; see the blocker
below. A generated effect plan is not a committed leave deduction.

Legacy hash-only services remain component compatibility. Installed HTTP effect
delivery requires the EOS reference/owner-read path; missing dependencies fail
closed, irrespective of a deployment profile named `test`.

## Implemented Foundation

1. The electronic-document terminal observer uses the existing EOS transaction
   coordinator for one deterministic child operation/outbox per effect. It runs
   separately from the business-proposal-only observer. Pending and rejected
   documents create no HR effect. Child failure rolls back terminal approval.
2. The immutable `GENERAL.ELECTRONIC_APPROVAL_EFFECT.GET` source binds the
   submitted revision, definition, company/employee, policy, approval-line and
   every blocking decision. Only an admitted HR service with
   `electronic-approval-effect:read` can read it. Hashes bind content; they do not
   authorize callers.
3. The existing EOS publisher has an explicit HR transport, complete typed ACK
   verification, due-time selection, bounded retry/backoff and durable `BLOCKED`
   state. Missing HR routing never falls through to AE. The opt-in
   `NEX_EOS_HR_EFFECT_DELIVERY_ENABLED=1` process configuration requires the HR
   endpoint and scoped EOS-to-HR token. Default activation remains off.
4. HR resolves the owner source instead of accepting caller-authored effect
   receipts. Receipt and exception/schedule mutation commit together. PostgreSQL
   uses scoped advisory locks with READ COMMITTED visibility before deduplication.
   Schedule assignment reuses the existing in-session store API.
5. Exact persisted WC decision replay precedes fresh human authorization so ACK
   recovery still works after role revocation. New decisions still require fresh
   OA. Existing service admission is not bypassed.
6. Legacy approval-only document definitions retain their behavior. Only the
   explicit `nex_hr.approval_effect.v2` handler accepts the new typed template.
   Installed HR HTTP delivery defaults to the verified owner-source path;
   legacy hash-only HTTP compatibility requires an explicit component-test
   state flag, not an environment/profile shortcut.

Migrations `2582_eos_hr_effect_delivery` and `2708_hr_effect_source_authority`
extend existing tables only. OpenAPI and the MyBee compatibility lock were
updated together. EOS committed HR sources/outbox identities and HR receipts
are protected against UPDATE/DELETE; delivery metadata remains mutable.

## Verification Results

These are separate, overlapping runs; their counts must not be summed.

| Run | Result | Boundary |
|---|---|---|
| Final focused regression | `119 passed` | EOS/HR component and owner-contract tests |
| Final signoff/legacy regression after whitespace/import cleanup | `103 passed`, `1 skipped` | existing opt-in installed PostgreSQL test not enabled |
| Actual OA/WC/EOS/HR PostgreSQL | `1 passed`, no skips | four-owner database component, not installed E2E |
| EOS owner Slice Gate | `3552 passed`, `93 skipped`; Gate **FAIL** | statement `96.43%`, branch `93.55%` |
| HR owner Slice Gate, old protected PostgreSQL enabled | `109 passed`, no skips; Gate **FAIL** | statement `84.81%`, branch `67.73%` |
| HR owner Slice Gate without protected PostgreSQL | `103 passed`, `6 skipped`; Gate **FAIL** | statement `80.30%`, branch `64.94%` |
| Contract validation | PASS | `310` schemas, `325` examples, `262` negative examples, `11` OpenAPI specs |
| A.9A source audit | PASS, `17` bindings, `0` issues | source contract only; Stage B remains blocked |
| Ruff on changed/new Python files; `git diff --check` | PASS | static checks, not product acceptance |

Both owner Gates retain statement `95%` and branch `94%` requirements. EOS
branch margin and the existing HR coverage deficit remain blockers. Neither
focused success nor a rounded coverage display is a Gate PASS.

The four-owner PostgreSQL test verifies actual OA membership authorization,
WC approval/HR-consent decisions and atomic role-pool claim, EOS terminal child
creation, role-revoked exact ACK recovery, and HR receipt/exception persistence.
Eight concurrent deliveries return the same receipt and create one exception.
Engine reconnect preserves that receipt. Populated source/receipt UPDATE and
DELETE are rejected. Migrations replay from the current file inventory, and all
four generated `w80_za9c_*` schemas are removed with zero schema residue.

All new migrations in this attempt ran in isolated schemas of the expected
`nex_*_test` databases under verified owner identities. Public/dev business
tables were not seeded or migrated by these tests. The existing privileged HR
role was not changed; least-privilege installation is still unproven.

The HTTP component cycle uses TestClient/MockTransport and component service
tokens. Actual PostgreSQL repositories and OA decisions do not make that an
installed signed-service journey. No Compose/container restart, OCI promotion,
Web/Playwright acceptance, DGX call, Checkpoint or Repository Full Gate was run.
Engine reconnect is not a process restart. Schedule atomicity and leave
conservation/denial tests are component evidence, not successful installed leave.

## Blocking Product Decision

The current leave ledger accepts legacy `CREDIT`/`ADJUST` records backed by
caller-authored, hash-only receipts. Their existence does not prove an HR policy
or authenticated entitlement issuer. Letting them fund the new installed leave
consumer would bypass A.9A's separate entitlement-authority requirement.

The consumer therefore rejects that funding with
`HR_LEAVE_ENTITLEMENT_UNPROVEN`, without a new receipt or ledger mutation. An
empty ledger also cannot fund a leave deduction. No successful leave journey is
fabricated by test-runner credits, direct SQL, or a special tenant rule.

Before closing C, a short separately agreed entitlement boundary must decide
the HR-authorized opening balance/import/adjustment command, current OA/company
authority, policy/evidence provenance, effective-date conservation, immutable
compensation and replay. Prefer the existing HR ledger and receipt storage;
ordinary `HR.LEAVE.REQUEST` must never mint entitlement. This record does not
authorize implementing a new entitlement API or assigning a new live scope.

Resume order: agree that contract, implement and verify positive/negative leave
consumption with actual PostgreSQL, close both owner coverage deficits without
lowering thresholds, then execute the planned two-lane Checkpoint. C is not
closed and `.9D`/Stage-B entry is not admitted by this attempt. Installed trust,
Compose/OCI promotion and full parent acceptance remain subsequent boundaries.

## Reports

- `reports/mybee/w80-ca00za9c/focused-final.xml`
- `reports/mybee/w80-ca00za9c/final-signoff-regression.xml`
- `reports/mybee/w80-ca00za9c/postgres-final.xml`
- `reports/mybee/w80-ca00za9c/source-contract-audit.json`
- `reports/quality/w80-ca00za9c-eos.json`
- `reports/quality/w80-ca00za9c-hr-protected.json`
- `reports/quality/w80-ca00za9c-hr.json`

Protected reproduction enables `NEX_MYBEE_W80_CA00ZA9C_POSTGRES_SMOKE=1` and
supplies the four owner `NEX_*_TEST_DATABASE_URL` values through the local secret
environment before running `tests/test_platform_mybee_w80_ca00za9c_postgres.py`.
Do not reuse dev databases or replace the source lookup with runner-authored
authority. Nonblocking Starlette/httpx and SQLite adapter deprecations remain.
