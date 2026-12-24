# W80-CA00Z-A.9F Installed Trust, Roles, Readiness And Compose/OCI

- Status: `IN_PROGRESS`.
- Entry: A.9E/E-A source and protected-component closure; current worktree includes
  those uncommitted changes. Existing immutable locks are retained.
- User approved committing verified E/E-A/F changes for a clean-source image
  build, without push. Canonical clean-source admission is not relaxed.
- HR floors remain statement 98% / branch 96%.

## Reuse And Scope

Reuse canonical image/build provenance, source contexts, admitted NSL wheel,
OpenBao provisioning/Transit, startup service-token bootstrap, TLS routing,
current database identity/migration inspection and isolated-schema acceptance.
Reuse canonical installed acceptance and its existing four workers, HTTP service
claim routes, restart and cleanup. No new process, queue, business table or NSL
capability is introduced. No DGX call is required.

## Implementation Decisions

1. Canonical WC-to-HR secret/grant is retired. EOS remains the sole installed
   terminal effect producer. Component-only legacy handler tests remain explicit.
2. EOS HR effect delivery is enabled in the shared canonical EOS API/publisher
   environment; the existing routed publisher is reused.
3. HR readiness requires actual authenticated components/persistence and disables
   compatibility fallback. Installed canonical/test/live profiles additionally
   require SIGNED_ONLY plus introspection and bounded fresh OA/EOS active-claim
   verification, exact HR caller/audience and minimal scopes. Liveness stays local.
   Public readiness never returns tokens, claim bodies, URLs or employee data.
4. Explicit OA attendance employee/manager/operator profiles grant SELF, SELF+
   TEAM, or SELF+company review/preview/close/reopen respectively. Existing users
   and ordinary profiles are not silently upgraded. Tenant Admin's existing user,
   Role/Group and session invalidation APIs remain the authority boundary.
5. Calendar/schedule/source/raw-ingest writers and manual leave entitlement grants
   are not enabled by these human profiles or a generic service:call token.
   Their governed actor-authorized entry remains separate from installed READ/
   period-operation admission. No service-only shortcut is presented as a UI grant.
6. Canonical secret construction uses current owner database inventory, including
   HR's real URL, rather than filling an omitted DB secret with random bytes.
   Shared test isolation accepts an explicit current database inventory while
   preserving historical callers, and tracks created schemas before migration
   so migration failure also cleans up.
7. Installed provisioning exposed the historical OA database CHECK allowlist
   still ending at WA. New migration `2561_oa_service_principal_hr` aligns both
   principal identity and token-revocation audience constraints with OA's existing
   known service inventory (HR and its collector included). Previous entries and
   unknown-service rejection are retained; no principal, scope or credential is
   automatically granted by the migration. No existing migration is rewritten.
8. Actual startup also exposed HR missing from the shared OpenBao reference
   parser. Resolver and provisioning now consume `CANONICAL_PLATFORM_OWNERS`
   instead of maintaining separate eight-/seven-owner regexes. Namespace,
   exact owner/target/version, AppRole policy and unknown-owner denial remain
   enforced. HR collector is not an owner secret namespace.

## Planned Verification

- Focused HR readiness rejection/recovery matrix and role/trust/packaging tests.
- Actual PostgreSQL regressions and strict HR 98%/96% Gate.
- Commit verified sources, then canonical complete 10-image build, non-root and
  packaged checks; no registry push. Build the current AE runtime from that set.
- Canonical Compose signed owner trust, restricted routes, readiness, startup/
  restart, dependency stop/recovery and zero-residue acceptance on isolated test
  schemas. Record exact image/release identities and redacted receipts.
- Parent A.9 full approval-to-capacity journey, backup/restore, final Repository
  Full Gate and Stage-B decision remain separate; F does not claim those early.

## Evidence

- HR owner Gate, with actual four-owner PostgreSQL regressions: `626 passed`,
  no skips, 5/5 commands; statement `99.41%`, branch `98.72%`.
  `reports/quality/w80-ca00za9f-hr-gate.json`, `w80-ca00za9f-hr-gate.log`,
  scoped coverage `w80-ca00za9f-hr.json` and JUnit `w80-ca00za9f-hr.xml`.
- Readiness/role matrix: 51 passed; installed runner orchestration: 32 passed;
  current trust, compatibility and immutable admission regression: 105 passed.
  `reports/quality/w80-ca00za9f-{readiness,runner,focused}.xml`.
- Actual OA PostgreSQL administrative login/revocation: 1 passed;
  `reports/quality/w80-ca00za9f-oa-postgres.xml`.
- OA owner Gate: 1458 passed, 18 existing opt-in skips; statement `96.31%`,
  branch `94.52%`; unchanged 95%/94% owner floors. The protected administrative
  PostgreSQL check above was executed separately, not counted as installed UI
  acceptance. `reports/quality/w80-ca00za9f-oa-gate.log` and scoped coverage
  `w80-ca00za9f-oa.json`.
- Web focused attendance/administration tests: 19 passed; `typecheck:v2` and
  `build:v2` passed. Logs: `reports/quality/w80-ca00za9f-web*.log`.
- Actual OCI/Compose proof remains pending at this source-verification commit.
  No installed PASS has been issued. The dedicated Compose project and all nine
  temporary schemas must be removed before installed acceptance can pass.
- First installed attempt failed during real OA principal provisioning with
  `OaServicePrincipalError`; all nine schemas and the dedicated Docker project
  were removed. A protected PostgreSQL regression reproduced
  `oa_service_principals_service_id_check` rejection before the migration.
  Failure receipt: `reports/deployment/mybee-w80-ca00za9f-installed-trust-attempt1.json`;
  pre-fix regression: `reports/quality/w80-ca00za9f-oa-admission-before.xml`.
- Post-fix actual OA PostgreSQL principal provisioning/revocation allowlist,
  administrative session regression and runner: `17 passed`; migration/database
  guardrail regression: `54 passed`. Reports:
  `reports/quality/w80-ca00za9f-{oa-admission,migrations}.xml`.
- Second installed attempt reached real signed startup of the other services,
  but HR failed closed on OpenBao reference admission. Zero Docker/schema
  residue was again verified. Shared resolver/provisioning/bootstrap and runner
  regression after canonical owner inventory reuse: `80 passed`;
  `reports/quality/w80-ca00za9f-openbao.xml`. Failure receipt retained as
  `reports/deployment/mybee-w80-ca00za9f-installed-trust-attempt2.json`.
