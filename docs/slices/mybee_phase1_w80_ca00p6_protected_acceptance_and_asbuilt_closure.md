# W80-CA00P.6 Protected Acceptance and As-Built Closure

## Status

- State: CLOSED
- Date: 2026-12-06
- Product acceptance revision: `b8a6a4af42df14a1cb8d8253c8376dee9cea08a2`
- Final verification revision: `785a073d7bc8cbbc1446cb88f8f84a3cd7f8c9f3`
- Database migration: none
- New queue or aggregate: none
- Installed topology: canonical Docker Compose release set

## Product Closure

W80-CA00P closed the remaining installed Project-application usability,
authority, evidence, and rejection gaps without introducing another workflow.

1. The authenticated applicant is the read-only Project owner for the admitted
   product command. Company and default NVT Project are resolved on the server
   from current authority and organization state.
2. PM and members are selected from an ACTIVE same-Tenant directory carrying
   account, name, and organization labels while commands retain stable subject
   identities.
3. The bounded overview and immutable attachment manifest participate in the
   application revision hash. Attachment bytes remain in private storage and
   private object references never reach the browser.
4. Committee reviewers see the exact submitted revision and can access its
   admitted attachments through the protected owner/approver boundary.
5. Rejection remains terminal. The requester sees the rejection time and the
   mandatory reviewer reason in Korean presentation format.
6. Replay, optimistic concurrency, attachment tamper, ambiguous authority,
   inactive/cross-Tenant identity, and stale approval paths fail closed.

## Protected Installed Journey

The protected journey used the canonical installed services and actual test
PostgreSQL databases. Database identity and migration admission passed for all
eight service databases with 227 applied migrations. OpenBao, RustFS,
Qwen3.8-Flash-Next generation, and authenticated Playwright were all active.

- Approved request: `T097R260001`
- ACTIVE Project: `T097D260001`
- Project owner: `M10-REQUESTER`
- Project Manager: `M10-BUSINESS-1`
- Synchronized authority: four OA Project grants and one AE Project Agent
- Rejected request: `T097R260002`
- Rejection receipt: `2026/12/06 15:26:10`
- Rejection reason: `Project 범위와 첨부 근거를 보완해 주세요.`

The journey proved committee approval and rejection, exact attachment review,
downstream Project-scoped proposal-to-Journal processing, service restart,
idempotent decision replay, cross-Tenant denial, and zero database residue. It
recorded 23 authenticated screenshots. All screenshots were visually inspected
for coherent layout and overlap after their semantic DOM assertions passed.

## Packaging Evidence

The product runtime source was frozen at `b8a6a4af`. Canonical OCI packaging
passed for nine images with nine manifest digests, nine non-root users, and 12
background process checks. The complete release-set digest is
`sha256:2444bce409d23d9334139f35fac0f128f5ffc3439582d063f65af5ffacc1b183`.
The installed AE product-runtime image ID is
`sha256:87b2fe2b5bd5c493f51f7343660918249ac1763b1ec6e3182b40b6b843de1fc7`.
No registry push was performed.

## Regression and Coverage

- Focused Project-application regression: 126 passed, 2 skipped.
- AE Slice Gate: 7,452 passed, 57 protected skips; statement `96.40%`, branch
  `94.42%`; product statement `96.96%`, product branch `94.68%`.
- EOS Slice Gate: 2,796 passed, 78 protected skips; statement `96.92%`, branch
  `95.09%`.
- Repository Full Gate: PASS, run ID `w80-ca00p6-20261206-r4`, 1,931 test
  files, nine owner lanes limited to two concurrent lanes, plus serial
  integration/repository closure.
- Repository coverage: statement `96.01%`, branch `94.75%`.
- Coverage split: product `98.09%` / `96.44%`; test and smoke harness `93.53%`
  / `91.43%`.
- Contracts: 282 schemas, 322 examples, 260 negative examples, and 10 OpenAPI
  documents passed.
- AE Web: 434 Node tests and 231 React tests passed; typecheck, production
  cutover, and Full Web Acceptance passed.
- Full Web Acceptance: six journeys, 71 checks, 16 screenshots, zero failures.

The Full Gate initially exposed two baseline drifts and a statement-coverage
margin of `95.98%`. The closure reconciled the platform loopback inventory to
65/40, advanced the admitted OA/AE OpenAPI lock digests, and added fail-closed,
replay, malformed, and concurrency coverage around active Project application
branches. No threshold was lowered.

## Evidence

- `reports/deployment/mybee-w80-ca00p6-installed-acceptance.json`
- `reports/mybee/w80-ca00m10-tenant-to-journal/`
- `reports/deployment/canonical-platform-oci-image-build.json`
- `reports/deployment/canonical-platform-ae-runtime-image.json`
- `reports/quality/full-test-phase-parallel-latest.json`
- `reports/quality/parallel/w80-ca00p6-20261206-r4/`
- `reports/coverage/coverage.json`

## Closure Decision

W80-CA00P is CLOSED. Installed Project applications no longer trust browser
authority fields, reviewers receive the exact immutable business evidence, and
requesters receive a durable terminal rejection receipt. The exact product
runtime and final repository verification revisions are both recorded so the
release evidence remains reproducible.
