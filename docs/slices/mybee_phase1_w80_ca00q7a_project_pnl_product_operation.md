# W80-CA00Q.7A Project P&L Product Operation and NSL Skill Activation

## Status

- State: CLOSED
- Date: 2026-12-09
- Database migration: none
- New table or queue: none
- Remote provider: Qwen3.8-Flash-Next protected acceptance completed

## Objective

Promote Project P&L reconciliation from a repository-side projection into one
installed, authorized product operation. The operation must resolve an ACTIVE
Project and accounting period, admit directly attributed immutable Journal
facts, rebuild the existing P&L projection, and expose the result through a
signed NSL Skill selected by a natural-language IA request.

## Product Boundary

1. `FINANCE.PROJECT_PNL.RECONCILE` is the canonical operation name. Its public
   input is Project Code, fiscal year, and period number; Tenant and requester
   identities are injected by the trusted runtime.
2. EOS resolves the Project UUID, company, accounting-period UUID, functional
   currency, and eligible PostedJournal lines. The caller cannot submit those
   authority values.
3. Only Project-attributed `EXPENSE` or `REVENUE` Journal lines in the resolved
   period become deterministic `DIRECT` SourcePools. Existing SourcePool,
   projector, projection repository, and privacy components are reused.
4. Fresh OA `finance:report:read` authority is checked before projection data
   is returned. Project scope, Tenant scope, and payroll-sensitive detail fail
   closed.
5. The signed D04 Skill `FINANCE.PROJECT_PNL.RECONCILE` calls the strict EOS
   adapter. Tool catalog v3, signed Skill release v5, capability registry v6,
   runtime admission/activation v6, and coordinator activation v7 form one
   immutable current release set. Historical release files remain unchanged.
6. The IA intent profile requires an explicit canonical Project Code, fiscal
   year, and period. Missing or ambiguous values produce clarification instead
   of invented scope. A typed/hash-bound operation binding is compiled into
   literal Skill inputs.
7. No scenario value, Tenant, employee, Project count, allocation ratio, or
   fallback Project is embedded in product runtime code.

## Replay And Rebuild

The first request creates SourcePools and a projection when the posting
watermark is newer than the current projection. Repeating the same request
returns the same projection when source facts have not changed. A newer
eligible PostedJournal advances the immutable projection version. SourcePool
admission, concurrent convergence, restart replay, and cross-Tenant rejection
are covered without a new migration.

## Installed Journey

The protected runner extends the existing `W80-CA00Q.6` installation rather
than constructing a separate fixture path. After the dinner and night-taxi
Journals are posted, the requester enters a natural-language Project/period
P&L request in the IA Workspace. Playwright records the submitted request and
rendered result. PostgreSQL evidence binds the interaction to the exact
WorkIntent, typed operation binding, two PostedJournal SourcePools, and latest
P&L projection. After service restart the journey submits a new interaction
and requires a stable projection hash/version, stable SourcePool count, exact
checkpoint replay, and a second successful IA result.

## Verification

- focused EOS/AE/ownership regression: `60 passed`, `1 protected smoke skipped`
- historical AE compatibility run before ownership inventory reconciliation:
  `7424 passed`, `57 skipped`; the only failure was the explicit service-import
  inventory, which has been updated and its focused test passes
- contract validation: PASS (`284` schemas, `323` examples, `261` negative
  examples, `10` OpenAPI documents)
- Python and Node syntax validation: PASS
- EOS Slice Gate: PASS (`2926 passed`, `81 skipped`; statement `96.74%`,
  branch `94.70%`)
- AE Slice Gate: PASS (`7671 passed`, `57 skipped`; statement `96.34%`,
  branch `94.28%`)
- AE product coverage: statement `96.89%`, branch `94.54%`; both branch
  measures remain above the pre-Slice baselines (`94.27%` overall and
  `94.53%` product)
- actual installed PostgreSQL/Playwright/Qwen3.8 journey: PASS
  (`w80ca00q7a-20261209-14`)
- semantic generation: INTENT, CONTEXT, and PLAN all `ADMITTED` using immutable
  revision `hf:fc694b54fb0174e0913e6adf86691ef85a4ead47`
- database projection: Project `VO00D260001`, 2026 period 12, two direct
  PostedJournal SourcePools, direct cost `165000.0000`, operating result
  `-165000.0000`, `VERIFIED/CURRENT`
- restart/replay: stable projection hash, version, and SourcePool count; exact
  checkpoint replay; cross-Tenant projection absent
- owner-facing result projection: initial live inspection found the generic
  fallback card, so `FINANCE.PROJECT_PNL` was added to the typed
  `ae_business_result_summary.v1` contract. The repeated live and post-restart
  screenshots both show Project Code, period, revenue, direct cost, allocated
  cost, and operating result.
- release checks: Project P&L Skill release, registry, runtime admission, and
  activation locks all PASS without drift
- canonical OCI release: nine-image set complete; AE runtime
  `sha256:def49265aec2fdebb0dc750e48d375a03478c6757aa09e78bc0c46a53c3b393b`;
  AE product runtime
  `sha256:4f818a129d108d804def8b14cffbe368bf624ce858aeea2578f1f76483f4bb2c`
- cleanup: `zero_residue=true`
- `git diff --check`: PASS

## Evidence Paths

- EOS gate: `reports/quality/w80-ca00q7a-eos-slice-gate.json`
- AE gate: `reports/quality/w80-ca00q7a-ae-slice-gate.json`
- installed journey:
  `reports/deployment/mybee-w80-ca00q7a-project-pnl.json`
- browser evidence:
  `reports/deployment/mybee-w80-ca00q7a-browser-evidence.json`
- screenshots: `reports/mybee/w80-ca00q7a-project-pnl/`

The Slice is closed. No migration, new table, queue, fallback Project,
scenario-specific runtime branch, or browser-side P&L calculation was added.
