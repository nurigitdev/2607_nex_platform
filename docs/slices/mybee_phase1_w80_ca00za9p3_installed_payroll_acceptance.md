# W80-CA00Z-A.9P.3 Installed Payroll Projection Acceptance

- Date: `2026-12-31`.
- Status: `CLOSED_INSTALLED_PAYROLL_PROJECTION`; installed payroll acceptance `GRANTED`.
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

## Installed R3 Acceptance

R3 PASS: `reports/deployment/mybee-w80-ca00za9p3-installed-payroll-r3.json`.
Actual OpenBao, signed service communication, PostgreSQL, Compose, RustFS and
unmocked Playwright were used. The clean product image source is
`0415ed4618f0c76006c38d6362227bae2db48914`; the executed external harness head is
`9f031103`. Subsequent harness commits changed no OCI context/builder input,
and full build-input equivalence is recorded in
`reports/quality/w80-ca00za9p3-installed-r3.db.json`. These are reused source-bound
images, not images claimed to have been rebuilt at the later harness head.

- Public provisioning and independent WC/EOS source approval produced a
  nonempty finalized month: 10,080 scheduled/recognized minutes. Six private
  signed-response phase files verify the real receipts as originally observed;
  repeated reads have the same summary and distinct nonce/signature envelopes.
- Public confirmed reopen/reclose withdraws the old payroll result, then returns
  the new third close revision. SELECT-only observation retains 30 daily rows,
  three close revisions and two immutable employee snapshots. Restart, replay,
  current-authorized stored reads after source retirement and explicit scope
  regrant preserve the post-reclose summary/snapshot identity. Stored reads
  do not authorize fresh historical recomputation or revive former authority.
- Dedicated OpenBao v1-to-v2 rotation, bounded VERIFY_ONLY overlap, pinned
  admission restart and actual v2 signing pass. The next immutable admission
  explicitly revokes v1; the strict offline verifier rejects the actual old
  receipt. No forged owner-signature HTTP injection is claimed. Actual custody
  stop returns the exact HR signing-unavailable 503; restart/unseal recovers
  signed reads without unsigned or cached-success fallback.
- Ordinary, manager, HR-without-payroll, Tenant and Platform negative controls
  pass, including explicit Platform-home login. Foreign company, extra Tenant
  selectors, absent employee, expected-hash conflict and forged headers are
  refused. No second business Tenant's populated employee snapshot is claimed.
  Payroll scope alone grants no SELF/roster/review/close-history or period command.
- Scope revocation invalidates sessions and cached content; explicit reviewed
  regrant plus fresh login restores the same authorized result. SUSPEND denies
  both session and password login. ACTIVE alone still denies login until the
  existing separate credential-recovery boundary is satisfied; this run does
  not reseed credentials or claim recovery acceptance.
- Actual owner/worker restart passes. Payroll application DEBUG logs contain
  metadata only: AE 65 /HR 38 exchanges, no payroll payload capture. The optional
  proxy profile yields 3,862 metadata-only access entries without query, URL or
  header fields. Private custody/receipt evidence is distinct from application
  logs and excluded from Git.
- Nine existing DB public/schema inventories are unchanged; new schema residue
  is zero. This run's Docker containers/networks/volumes are all zero after
  cleanup. Built release images and earlier evidence remain intentionally kept.

Screens: `reports/mybee/w80-ca00za9p3-nex-hr-history-3b4cf493e972/`, 47 consecutive
`001_` through `047_` private PNGs. Desktop/mobile summary captures `011_`/`012_`
were visually reviewed; `018_`/`019_` cover reopen/reclose, `027_` restart and
`044_`-`047_` current authority/credential separation. Private evidence and public
admission generations v1/v2/v3 are retained under
`reports/private/nex-hr-history-3b4cf493e972/` with restricted access. No private
key is exported. Derived source/report/screen index:
`reports/quality/w80-ca00za9p3-closure-r1.json`.

R1/R2 failures and cleanup receipts remain visible. The fresh HR Gate above
retains the 98%/96% floors; no Repository Full Gate or DGX request was performed
in P.3. Installed payroll is now GRANTED, not the parent A.9. Post-HR-commit ACK
loss and consistent installed DR/AG observation remain separate requirements.
The inherited HR-limited topology's Tenant observability 502 is not accepted
as AG proof. Stage B remains BLOCK. No default human grant, automatic deployment
activation or indefinite credential renewal is implied.

Local commit/clean-source OCI and installed validation are explicitly approved;
push is not approved in this Slice.
