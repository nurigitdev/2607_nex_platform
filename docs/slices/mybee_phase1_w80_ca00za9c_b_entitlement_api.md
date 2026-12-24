# W80-CA00Z-A.9C-B HR Entitlement API And Authority Source

- Date: 2026-12-24
- Status: MANUAL_API_IMPLEMENTED_PROTECTED_COMPONENT_ACCEPTANCE_PASSED
- HR owner coverage minimum: statement 98%, branch 96%.
- Parent .9C/installed Stage-B admission remain separate.

Subsequent [EOS coverage and Checkpoint follow-up](mybee_phase1_w80_ca00za9c_eos_coverage_and_checkpoint.md)
passes the complete EOS owner Gate and reruns the strict HR/protected owner
acceptance. The two-lane Checkpoint fails on HR-expansion admission/contract/
topology regressions outside the entitlement commands; parent `.9C` remains
open pending reviewed reconciliation. The evidence below remains the dated
manual API implementation receipt, not a claim of installed activation.

## Implementation Decision

The first authoritative source is an explicit **manual HR owner decision**:
ISSUE/OPENING_BALANCE and ADJUST/CORRECTION. An authenticated HR operator
attests the opening balance or correction with exact minutes, period, source
reference/version/hash, policy reference/version/hash and mandatory reason.
Those references are audit inputs to that decision, not bearer grants or proof
of an external policy/import. The server issues the authority receipt only
after fresh OA action and EOS current employee/company/history verification.

No authoritative policy/import release store exists yet. Consequently automated
POLICY_GRANT and VERIFIED_IMPORT are not admitted by this v1 API. Adding
them requires a separately verified owner adapter, never relabelling a manual
input as external approval. No automatic annual entitlement formula is added.

AE derives tenant/actor from a validated Browser session. HR accepts that actor
only from an admitted AE service, and independently resolves the fresh OA/EOS
authority through the existing restricted workforce API. New scopes are
explicitly provisioned; no implicit Tenant/Platform Admin or leave-approver
privilege is added. A manual HR decision is not falsely represented as a WC/EOS
approval case; the receipt source discriminator and opaque HR decision reference
make its ownership explicit.

## Storage And Consumption

Reuse hr_approval_effect_receipt and hr_leave_balance_event. One additive
migration admits the two new operation/source variants and period/source
bindings on the existing receipt. Existing immutable triggers stay active.
No new table, queue or process is needed.

One authoritative opening balance is admitted per non-overlapping employee/
company/leave-class period. Subsequent changes append ADJUST against a proven
prior event in that period. Source identity is unique across command retries;
changed semantics and another requester's replay conflict. No legacy row is
rewritten or promoted. Period-bound proven credits alone fund installed leave;
legacy amounts never contribute to usable balance.

ISSUE, ADJUST and approved leave consumption share the same scoped PostgreSQL
transaction lock and reload ledger state before conservation. Receipt and
events commit together. Conservation covers every effective-date boundary,
including future reservations/use; an adjustment cannot invalidate existing
usage. Existing leave delivery gains a server-derived entitlement-period
binding, preserving the immutable EOS effect and ACK identity.

## Verification

Verify API/session/service admission, ordinary approver denial, stale/inactive
OA, target/company/history proof, exact integer/period validation, source/
opening uniqueness, correction references, compensation and temporal
conservation. Exercise ISSUE -> approved leave -> ADJUST with actual PostgreSQL,
concurrent duplicate/debit/consume, reconnect, immutable trigger rejection,
cross-Tenant and cleanup. Run the full HR owner Gate at 98%/96%; distinguish
component transport tests from installed Compose/Playwright acceptance.

## Implemented Product Surface

| Layer | Endpoint | Operation |
|---|---|---|
| AE authenticated session facade | POST /api/v1/hr/leave-entitlements:issue | AE.HR_LEAVE_ENTITLEMENT.ISSUE |
| AE authenticated session facade | POST /api/v1/hr/leave-entitlements:adjust | AE.HR_LEAVE_ENTITLEMENT.ADJUST |
| HR admitted AE service command | POST /internal/v1/leave-entitlements:issue | HR.LEAVE_ENTITLEMENT.ISSUE |
| HR admitted AE service command | POST /internal/v1/leave-entitlements:adjust | HR.LEAVE_ENTITLEMENT.ADJUST |

The typed command forbids body tenant, actor, authority receipt and arbitrary
event kinds. It binds command UUID, company UUID, employee, class, period,
effective date, exact signed integer minutes, source/policy references,
versions/hashes, mandatory reason and correction prior-event UUID. Canonical
semantics include the actor but exclude freshly renewed OA/workforce receipt
times. Another requester cannot recover an existing command as their own.

ManualHrEntitlementAuthoritySource reuses HttpEosHrAuthorityClient and the
existing EOS workforce endpoint. EOS checks fresh exact OA action, the actor's
current company and an active target profile. HR checks complete current
membership, request binding and source freshness. Past effective dates also
require complete historical workforce proof under the same OA revision.
Company-local dates are resolved explicitly at UTC/local-day boundaries.
Fresh authority is checked again after acquiring the ledger lock.

The grant receipt identifies issuer nex-hr and MANUAL_HR_OWNER_DECISION, with
an opaque HR decision reference, full typed command and OA/EOS evidence. It is
not a fabricated WC case, external policy approval or signed receipt. Current
service admission plus verified current user authority authenticates issuance;
hashes only bind the immutable contents.

Migration 2709_hr_leave_entitlement_authority adds period/source/class columns
and constrained operation/source variants to the existing receipt, with source
and opening uniqueness. It does not rewrite legacy rows or alter immutable
triggers. The existing ledger stores CREDIT and signed ADJUST; proven period
metadata also binds the existing approved-leave receipt. All mutations are in
one HR transaction with the same PostgreSQL advisory-lock identity used by
approved leave consumption.

The API balance and persistent attendance-self projection now share the proven
period/as-of calculation. Unproven legacy rows are excluded from usable balance
in both views, including when they coexist with newly issued authority. Legacy
hash-only component behavior remains isolated behind explicit test compatibility.

AE/HR OpenAPI and the MyBee compatibility lock are updated together. Canonical
AE-to-HR trust includes the two service scopes; HR-to-EOS reuses its existing
restricted workforce-read grant. Deployment requires the updated token grant
and migration admission before use; no token is fabricated or silently renewed
by this change. Existing users receive no implicit HR permission.

## Actual Verification

| Check | Result |
|---|---|
| Complete HR owner Gate, PostgreSQL enabled, explicit 98%/96% floors | 392 passed, no skips; 5/5 commands PASS |
| HR statement coverage | 99.17% (2037/2054) |
| HR branch coverage | 98.33% (529/538) |
| New entitlement API, service, verified ledger helpers and consumer | 100% measured statement/branch in this owner run |
| New actual OA/WC/EOS/HR PostgreSQL cases | 3 passed |
| Final protected PostgreSQL plus peer/contract regression | 85 passed, no skips |
| Source-only A.9A contract audit | PASS; Stage B remains blocked |
| Ruff and git diff whitespace check | PASS |

These runs overlap and must not be summed as distinct tests. No threshold,
coverage target/exclusion or owner-test selector was weakened.

The actual four-owner cases exercise the public AE facade, HR HTTP API,
restricted EOS HTTP authority source and real OA authorization repositories.
They verify issuance -> real WC approval/consent -> EOS approved leave source
-> HR consumption -> valid correction, denial of over-debit and foreign scope,
revoked-user authority even with an old Browser token, restored-authority exact
replay, engine reconnect, populated-table UPDATE/DELETE rejection, eight-way
same-command delivery, competing debits, source uniqueness and a concurrent
consume/debit conservation race. Only one competing spend commits.

Database identities are checked before generated-schema migration. Current
migration inventory and replay are verified for all four owners; all generated
schemas are removed in finally with zero residue. HR reaches migration 2709
in these isolated schemas only. Public/dev business tables and database roles
are not modified. The pre-existing privileged HR role is not claimed as a
least-privileged installed runtime.

HTTP TestClient/MockTransport connects actual owner handlers in-process. It is
not Docker Compose, real network TLS/service-trust acceptance, container restart
or Playwright evidence. Reconnect is not a process restart. No remote provider,
new queue/table/process, OCI rebuild, Checkpoint or Repository Full Gate was run.
Statutory accrual, automatic policy grants, verified external imports, inactive
employee correction policy and broader installed HR UI/operations remain future
boundaries. EOS branch coverage and the planned Checkpoint still block parent
.9C closure; this record does not authorize Stage-B entry.

## Reports And Reproduction

- reports/quality/w80-ca00za9cb-hr.json
- reports/mybee/w80-ca00za9cb/hr-slice-gate.json
- reports/mybee/w80-ca00za9cb/postgres.xml
- reports/mybee/w80-ca00za9cb/protected-final.xml
- reports/mybee/w80-ca00za9cb/peer-contract-regression.xml
- reports/mybee/w80-ca00za9cb/source-contract-audit.json

Enable NEX_MYBEE_W80_CA00ZA9_POSTGRES_SMOKE=1 and
NEX_MYBEE_W80_CA00ZA9CB_POSTGRES_SMOKE=1; supply the OA/WC/EOS/HR
NEX_*_TEST_DATABASE_URL values through the local secret environment. Run:

    COVERAGE_FILE=reports/quality/w80-ca00za9cb-hr.coverage \
      .venv/bin/python scripts/quality/run_tiered_quality_gate.py slice \
      --service nex-hr --statement-min 98 --branch-min 96 \
      --report-path reports/quality/w80-ca00za9cb-hr.json

Keep common Gate defaults and the two-owner-lane Checkpoint topology unchanged.
Nonblocking Starlette/httpx and SQLite adapter warnings remain.
