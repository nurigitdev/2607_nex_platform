# W80-CA00M.8 Protected PostgreSQL, Playwright, and Repository Gate

**Status:** COMPLETE / EXACT-HEAD PROTECTED ACCEPTANCE PASSED

**Completed:** 2026-12-01

**Parent:** W80-CA00M

## Closed Boundary

- OA-backed Platform administration and Tenant administration remain separate
  authority domains with independent scopes.
- Platform administrators own Tenant lifecycle and shared Platform observation
  or control. Tenant administrators own only users, roles, groups, access
  history, and Tenant-safe observation inside their admitted Tenant.
- User removal is a soft lifecycle transition. Subject, membership,
  authorization, session-revocation, and access-audit history remain durable.
- AG control and observation are independently admitted. MO, CX, and service
  projections expose no endpoint, credential, model revision, object
  reference, private content, or cross-Tenant aggregate.
- AE Web uses only the same-origin AE administration facade. Menus and direct
  routes follow server-issued scopes rather than browser role labels.
- W80-CA00M.8 added no table, queue, or migration. Remote generation,
  embedding, and reranking providers were not required.

## Actual PostgreSQL Evidence

The protected acceptance connected with the exact service identities below:

| Service | Database user | Test database |
| --- | --- | --- |
| OA | `nex_oa_user` | `nex_oa_test` |
| AG | `nex_ag_user` | `nex_ag_test` |
| AE | `nex_ae_user` | `nex_ae_test` |
| CX | `nex_cx_user` | `nex_cx_test` |
| MO | `nex_mo_user` | `nex_mo_test` |

The test created an isolated schema in each database, applied the current
service migration inventory, and passed in `8.66s`:

```text
1 passed in 8.66s
```

The journey proved Platform bootstrap, Tenant creation and exact replay, first
Tenant Admin admission, user creation and suspension replay, no physical user
deletion, access-audit persistence, cross-Tenant denial, reserved Platform
scope anti-escalation, actual CX usage projection, AG redaction, and cleanup of
all five isolated schemas.

This acceptance found a real PostgreSQL adapter defect: textual SQL carrying a
raw Python `dict` could not be adapted by psycopg for a JSONB column. The OA
administration repository now binds canonical sorted JSON text on PostgreSQL
and SQLite. Focused OA regressions passed after the repair.

## Authenticated Playwright Evidence

The W80-CA00M.8 Chromium acceptance passed `13/13` checks and wrote four
screenshots under `reports/mybee/w80-ca00m8-playwright/`:

1. `01-platform-administration.png`
2. `02-platform-tenant-lifecycle.png`
3. `03-tenant-administration.png`
4. `04-tenant-safe-observability.png`

The evidence proves Platform control visibility, Tenant lifecycle, Tenant user
and authorization management, access history, Tenant-safe status, hidden
Platform menus for Tenant Admin, direct-route denial, and opaque provider
details.

The exact-head Full Gate also exposed a stale legacy operations journey after
the hierarchical navigation cutover. The smoke now opens `관리` and then
`운영/진단`, matching the canonical application shell. The complete Web
acceptance passed with `6` journeys, `71` checks, and `16` screenshots.

## Focused and Checkpoint Verification

- W80-CA00M.1-.8 focused aggregate: `96 passed`, `1 skipped`; the skipped test
  is the protected PostgreSQL profile when its explicit environment flag is
  absent.
- Final two-lane Checkpoint Gate:
  `parallel_checkpoint_gate=pass tests=1792 duration=2360.606s`.
- Checkpoint statement coverage: `98.09%`.
- Checkpoint branch coverage: `96.50%`.
- All nine owner lanes, serial integration, repository closure, contract
  validation, Golden Journey transition audit, and demo/product dependency
  audit passed.

## Exact-Head Repository Full Gate

The final run used the admitted two-lane profile:

```text
NEX_QUALITY_GATE_EXECUTION=parallel
NEX_QUALITY_GATE_MAX_PARALLEL=2
NEX_QUALITY_GATE_RUN_ID=w80-ca00m8-full-exact-head
```

Results:

- Parallel Full Gate phase: `1,908` test files in `3626.734s`.
- Combined JUnit: `24,940` tests, `0` failures, `0` errors, `207` skipped.
- AE owner lane: `6,684 passed`, `44 skipped`.
- OA owner lane: `1,274 passed`, `12 skipped`.
- AG owner lane: `2,579 passed`.
- CX owner lane: `3,412 passed`.
- MO owner lane: `1,207 passed`, `6 skipped`.
- WC owner lane: `540 passed`, `14 skipped`.
- EOS owner lane: `2,584 passed`, `74 skipped`.
- WA owner lane: `324 passed`, `12 skipped`.
- Shared runtime lane: `2,133 passed`, `1 skipped`.
- Serial integration: `1,147 passed`, `24 skipped`.
- Serial repository regression: `2,849 passed`, `20 skipped`.
- Repository statement coverage: `96.15%` against the `96.00%` threshold.
- Repository branch coverage: `94.96%` against the `94.00%` threshold.
- Product statement/branch coverage: `98.09%` / `96.50%`.
- Smoke/test-harness statement/branch coverage: `93.59%` / `91.64%`.
- Contract validation: `281` schemas, `322` examples, `260` negative
  examples, and `10` OpenAPI documents.
- Canonical generation binding audit passed for `Qwen3.8-Flash-Next` on port
  `9111`; no live provider call was needed by this Slice.

## Baseline Reconciliation

The Gates correctly identified and closed five repository consistency gaps:

1. the administrative authority audit now points to the explicitly admitted
   AG legacy-observer compatibility branch;
2. the deployment-coupling inventory includes the new AE and AG administration
   adapters and freezes `61` loopback occurrences across `38` files;
3. the MyBee platform lock carries the current additive OA and AE OpenAPI
   digests;
4. the S148 observability smoke tokens carry the explicit Platform observation
   and control scopes required by the new authority boundary;
5. the full Web operations journey follows the current `관리` hierarchy.

No coverage threshold was lowered. Existing non-blocking Starlette/httpx
deprecation and frontend bundle/module warnings remain unchanged.

## Acceptance Reconciliation

| Requirement | Evidence |
| --- | --- |
| Platform/Tenant authority separation | OA authority contract and five-DB journey |
| Tenant lifecycle and first admin | OA PostgreSQL provision/replay assertions |
| Soft user lifecycle | OA suspension, retained row, audit assertions |
| Anti-escalation and isolation | Reserved-scope and cross-Tenant denials |
| Observe/control split | AG scope contract and role-separated browser views |
| Tenant-safe MO/CX status | Projection tests and actual CX SQL source |
| Same-origin UI authority | Authenticated Chromium request and route checks |
| Privacy | Provider-detail opacity and redaction assertions |
| Replay/restart safety | Command replay and repository restart regressions |
| Zero residue | Five isolated schemas removed after the protected run |
| Coverage preservation | Statement `96.15%`, branch `94.96%` |

## Handoff

W80-CA00M is closed. Future administration work must extend these OA-backed
authority domains and Tenant-safe projections. It must not restore generic
`admin/operator` labels as a substitute for explicit Platform or Tenant
scopes, expose shared control to Tenant administrators, or physically delete
user identity and audit history.
