# W80-CA00Z-A.9P.3 Installed Payroll Projection Acceptance

- Date: `2026-12-31`.
- Status: `COMPONENT_VALIDATED_INSTALLATION_PENDING`; installed payroll acceptance `NOT_GRANTED`.
- Parent: [A.9P contract](mybee_phase1_w80_ca00za9p_payroll_attendance_contract.md).
- Entry: [P.2 signed owner/AE component](mybee_phase1_w80_ca00za9p2_signed_payroll_read.md).
- Parent A.9 `NOT_GRANTED`; Stage B `BLOCK`.

## Scope And Product Reuse

Reuse H.4's real OpenBao/TLS/Compose, isolated nine-database migration admission,
public Tenant/organization/user provisioning, independent historical-source
approval, confirmed HR month and restart/cleanup. No mocked network is installed;
test data supplies inputs, not grants, close rows or approval receipts. The only
direct bootstrap writes are the existing installer-root/initial credential
exceptions. Business changes use public AE commands and actual WC/EOS approval;
database observations are SELECT-only.

The operator-only `hr_payroll_custody.py` reuses the existing Transit provisioner
and P.2 admission builder, creating a dedicated non-exportable RSA key and
separate signer/provisioner AppRoles. HR receives only the signer file pair;
AE receives public admission only. No OA token or NSL artifact key is reused,
and runtime imports no provisioning tool. Versioned public admissions are
write-once with a shared HR/AE digest pin. Root bootstrap credentials never enter
HR/AE containers or public acceptance receipts.

The same operator module has a CLI (`--help`), not an acceptance-only injection:
explicit TLS address/CA, prepared absolute `--runtime-dir`, hash-pinned OA public
JWKS exclusion input and a private installer-root credential file for initial
provisioning. `--rotate --generation N` uses the separate limited provisioner
credential files, not root. It emits public admission filename/digest settings
only. Initial reprovisioning refuses existing custody before remote mutation;
past admission files are never overwritten. Default enrollment is a bounded
one-day window; signer leases are 5m/10m max and AppRole secret IDs 24h. Operators
must renew reviewed admission/credentials before expiry, not rely on indefinite
runtime keys. The existing P.2 admission CLI supports explicit validity review.

`hr-payroll-signed-read.override.yaml` is an explicit optional profile over the
existing processes. HR readiness requires active purpose admission when this
profile is required. Without admission the normal P.2 route stays unavailable.
No table, migration, queue, worker, business codebook or automatic human grant.
P.2 immutable contract/admission/rollback artifacts are preserved unchanged.

The browser adds a payroll-scope-only `급여 근태 요약` view under attendance. It
shows six finalized minute classes after an explicit employee/month query,
not daily access records, private reasons, money, raw JSON or a JWS. Company
label resolution reuses the existing COMPANY context with the exact payroll
action; payroll cannot use roster, SELF, review, close or reopen APIs. The
server's current OA/EOS check remains decisive. Query results are owner-session
scoped, no-store and withdrawn on error/selector change; no fake success in mock
mode. Existing navigation/routes remain compatible.

## Ordered Acceptance

1. Focused operator/custody, context-only authorization, signed consumer,
   readiness, Web projection/cache and orchestration regression.
2. Fresh HR owner Gate at unchanged statement 98% /branch 96% floors, with
   actual isolated PostgreSQL flags and nine-DB before/after observation.
3. With approved local commit, clean-source OCI release and AE product image.
   No dirty-source override or re-labelled historical image.
4. Reuse public reviewed historical setup to build a nonempty finalized month.
   Explicit public Role/Group provisioning grants payroll read only.
5. Payroll positive/replay; ordinary, manager, HR-without-payroll, Tenant and
   Platform negative controls; owner-company binding and forged selector/header
   refusal; no inferred HR administrative access.
6. Reopen/reclose through public confirmed commands; no old-close fallback,
   stable read/restart identity and immutable original source rows.
7. Actual dedicated key rotation, old-key revocation and owner/worker restart;
   current scope revocation/user suspension and explicit reactivation do not
   revive old sessions. Preserve original receipt and report files.
8. `001_` consecutive Playwright images, source-bound image identities and
   read-only PostgreSQL receipts. DEBUG payroll exchanges are metadata-only.
   Optional profile disables Uvicorn access logs and projects Traefik logs to
   method/status/timing/service metadata without URL/query/header fields.
9. Finally remove only this run's Compose project/volumes/isolated schemas and
   compare all nine existing public/schema inventories. No DGX calls.

## Validation And Decision

Pre-installation validation:

- Focused authority/signed-owner/readiness regression: 75 PASS,
  `reports/quality/w80-ca00za9p3-focused-r1.xml`.
- Existing installed trust/history/canonical orchestration: 136 PASS,
  `reports/quality/w80-ca00za9p3-installed-regression-r1.xml`.
- Custody/predecessor-admission regression: 62 PASS,
  `reports/quality/w80-ca00za9p3-custody-regression-r1.xml`; final entry/fault
  guards: 13 PASS, `reports/quality/w80-ca00za9p3-entry-regression-r3.xml`.
- Web: 314 React tests and 460 Node tests PASS; reports
  `reports/quality/w80-ca00za9p3-react-full-r1.xml` and
  `reports/quality/w80-ca00za9p3-node-full-r2.xml`. Typecheck/build PASS; existing
  module-directive/bundle-size warnings remain visible.
- HR Slice Gate: 5/5 PASS, 1,050 PASS /1 separate legacy I.6B opt-in skip,
  statement 99.5688416211555% /branch 98.65384615384616%, unchanged 98%/96%
  floors. Actual PostgreSQL flags include P.1/P.2; nine existing public/schema
  inventories unchanged, no new residue. Evidence:
  `reports/quality/w80-ca00za9p3-nex-hr-r1.{gate,coverage,db}.json` and
  `reports/quality/w80-ca00za9h4c-p3-nex-hr-r1.log`.
- Ownership inventory: 2,178 files, resolved missing/duplicate 0/0. Prior raw
  source-unowned/multi-owned counts are retained, not zeroed.
- P.2 admission reproducibility, Ruff and whitespace checks PASS.

Installed R1 reached actual nonempty 10,080-minute summary, all five negative
role controls, reopen/reclose, dedicated v2 signing and 25 numbered screens.
It then failed a harness assertion: HR correctly returned a custody-outage 503
using its existing Problem Details `title`, while the runner read AE's
`error_code` field. Product code, policy and floors were not changed. The new
fault regression consumes an actual HR handler problem response. Preserve
`reports/deployment/mybee-w80-ca00za9p3-installed-payroll-r1.json` and
`reports/quality/w80-ca00za9p3-installed-r1.db.json`: failed attempt, not acceptance;
nine-DB public/schema and Docker cleanup PASS with zero new residue.

R2 passed typed custody outage/recovery, v2 signing, old-key revocation and actual
owner/worker restart. Its scope revocation/regrant and suspension refusals also
worked, but the runner incorrectly expected account ACTIVE to reactivate the
disabled password credential. Existing K explicitly requires continued login
denial until a separate credential recovery. Preserve that contract: finish
all positive source/restart views first, then perform terminal suspension and
verify that ACTIVE alone revives neither the old session nor credential. No
credential reseed, automatic recovery, new API or privilege weakening. R2 FAIL,
33 screens and zero-residue receipts are preserved separately.

Installed validation is pending. Failed attempts and their cleanup receipts must
stay visible. An operator/HTTP mock test is not real custody or installed authority.
No Full Gate or parent closure is implied. Post-HR-commit ACK loss and consistent
installed DR/AG observation remain separate A.9 requirements.

Local commit/clean-source OCI and installed validation are explicitly approved;
push is not approved in this Slice.
