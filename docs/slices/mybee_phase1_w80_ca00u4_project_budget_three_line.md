# W80-CA00U.4 Project, Budget, Three-Line, and Atomic Activation Closure

## Status

- Status: CLOSED
- Parent: `W80-CA00U`
- Journey: `TEST_MYBEE_002`
- Compatibility source: `W80-CA00Q.2`, `W80-CA00S.8B.7`
- Corrective dependency: `W80-CA00U.4A`
- Next Slice: `W80-CA00U.5`

## Objective

Run the Project rejection, immutable revision, resubmission, committee approval,
initial Budget activation, and three-line approval contract through the installed
product path. All mutations must cross the Web or a protected service API. Direct
database access is limited to post-action evidence.

## Implementation

### Profile-driven Project and Budget input

The installed Q2 browser runner now consumes the admitted v2 profile for:

- `ROUGH` or `ACCOUNT_DETAILED` initial Budget intent;
- account codes, amounts, and rationale;
- approval and consent selectors;
- zero to five Project reference recipients.

No Tenant, Project count, account code, ratio, or principal is fixed in product
code. Legacy v1 defaults remain only in the compatibility runner and are not
admitted by this Slice.

### Three-line revision and delivery evidence

Each rejected and resubmitted Project revision is checked against the existing
generic approval-line revision contract. The installed browser receipt and
PostgreSQL evidence verify:

- one immutable approval-line revision per approval case;
- `APPROVAL`, `CONSENT`, and `REFERENCE` bindings from the admitted profile;
- non-blocking WC reference delivery for each selected recipient;
- approval case and application revision alignment.

### Atomic initial Budget activation

The parent Q2 journey is composed with the existing S8B.7 Budget closure. A
`ROUGH` intent is detailed through the installed Web path; an
`ACCOUNT_DETAILED` intent uses the approved account lines directly. The runner
then verifies the existing initial request, Budget, authority binding, spending
readiness, replay, and restart invariants. No new table, queue, or migration is
introduced.

### OA signed bootstrap alignment

Installed execution exposed that the local credential ensure route still used
the legacy mock-token parser while canonical Compose issues signed service
tokens. The route now reuses the common OA identity admission boundary and
requires `identity:bootstrap:write` for mutation. Read access retains the normal
service scope. Error evidence contains only HTTP status, error code, and changed
JSON paths; token and payload values are never recorded.

## Productization Decisions

- Existing Project, approval-line, WC reference, and Budget stores are reused.
- Product state changes use Web or protected APIs only.
- References remain non-blocking and do not affect terminal committee approval.
- Acceptance input is supplied by a protected v2 profile, not a business fixture
  imported by a product image.
- The installed runner requires actual OA, WC, EOS, and AE PostgreSQL databases,
  canonical Compose, and Playwright.

## Verification

- Focused Project facade regression: PASS (`63 passed`).
- AE owner Slice Gate: PASS (`7,748 passed`, `58 skipped`), statement
  `96.30%`, branch `94.13%`. The branch result is above the prior
  `94.11%` baseline after malformed authority-receipt coverage was added.
- AE Web owner Slice Gate: PASS (`297 passed`), commands `4/4`.
- OA owner Slice Gate: PASS (`1,371 passed`, `15 skipped`), statement
  `96.42%`, branch `94.64%`, commands `5/5`.
- Contract, Golden Journey transition, demo/product dependency, and AE coverage
  ownership audits: PASS.
- Node syntax check: PASS.
- Ruff import/error checks: PASS.
- `git diff --check`: PASS.
- Canonical nine-image release set at source revision `079b6367ab8a`: PASS
  (`9` artifacts, `9` manifest digests, `9` non-root images, `12`
  background checks, no registry push).
- Installed AE product runtime admission: PASS, image ID
  `sha256:c5cea08aeec07214580bffbb0ac0bd841e442e067b9a7e8f57f1766514c009e7`.
- Installed actual PostgreSQL, Compose, Playwright, restart, replay, and
  zero-residue gate: PASS. The receipt records actual test PostgreSQL,
  actual Playwright, all four required services READY before and after restart,
  immutable rejected/approved revision cases, atomic initial Budget activation,
  non-blocking references, and zero pending queue residue.
- Playwright evidence: `17` screenshots under
  `reports/mybee/w80-ca00u4-project-budget-three-line/`.
- Machine-readable evidence:
  `reports/deployment/mybee-w80-ca00u4-project-budget-three-line.json`,
  `reports/quality/w80-ca00u4-ae-slice-gate.json`, and
  `reports/quality/w80-ca00u4-oa-slice-gate.json`.

## Closure

`W80-CA00U.4` is closed. Project rejection and immutable revision resubmission,
three-line approval, non-blocking reference delivery, committee approval,
initial Budget activation, restart/replay, and zero-residue behavior are proven
through the installed product path. `W80-CA00U.5` may proceed from this baseline.
