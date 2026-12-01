# W80-CA00M.9 Installed Administration Live Journey and Restart Acceptance

**Status:** CLOSED / PROTECTED ACCEPTANCE PASS

**Date:** 2026-12-02

**Prerequisite:** W80-CA00M.9A

## Boundary

This Slice reuses the canonical single-host Docker Compose installation and its
OpenBao, signed service-token, RustFS, PostgreSQL, health, heartbeat, restart,
and cleanup admission. It does not introduce a second deployment topology.

The administration journey uses isolated schemas inside all eight service-owned
`*_test` PostgreSQL databases. It applies the current migration inventory,
passes the scoped URLs to the installed containers, and drops every schema only
after Compose shutdown. Remote model providers are not contacted.

## Journey

1. Install a bounded Platform Administrator bootstrap credential and active
   Platform grants.
2. Perform scope-omitted Platform Administrator login through AE Web.
3. Create a Tenant and first Tenant Administrator through the actual AE facade,
   then replay the same command.
4. Activate the first administrator invitation credential and log in without a
   browser-authored scope list.
5. Create an accounting approver profile, Tenant Role, Tenant Group, member
   assignment, and Role assignment through the protected facade.
6. Prove ordinary user login/logout, leave a second active session, suspend the
   user, and prove immediate forced revocation plus subsequent login denial.
7. Prove Tenant-safe CX/MO observation, hidden Platform controls, direct-route
   denial, cross-Tenant denial, and redacted provider detail.
8. Restart OA, AE, AG, AE Web, and all four current domain workers, then prove
   Tenant, authority, suspension, access-audit, worker heartbeat, and bounded
   startup-token bootstrap restoration.
9. Preserve eight Playwright screenshots and finish with zero isolated-schema
   residue.

The UI now sends the OA-required `credential_bootstrap_ref` when creating the
first Tenant Administrator. Password activation remains an invitation/bootstrap
boundary; the acceptance provisioner performs that activation outside the
browser and never records the generated password.

## Evidence Contract

- runner: `scripts/deployment/run_mybee_w80_ca00m9_installed_administration.py`
- Playwright: `apps/nex-ae-web/scripts/runMyBeeW80Ca00M9InstalledAdministration.mjs`
- report: `reports/deployment/mybee-w80-ca00m9-installed-administration.json`
- screens: `reports/mybee/w80-ca00m9-installed-administration/`
- expected outcome: actual Compose, OpenBao, RustFS, test PostgreSQL,
  Playwright, restart recovery, command replay, cross-Tenant denial, and zero
  residue all pass.

## Protected Acceptance

The final run used the exact implementation commit `bd781ca057e0` and its
complete nine-image release set.

- status: `PASS`
- actual Compose / OpenBao / RustFS: `true / true / true`
- actual service-owned test PostgreSQL databases: `8`
- Playwright screenshots: `8`
- release-set digest:
  `sha256:a684c6f2481db99180db0783087e8d197fbd5787b125858cd8f4d06bd95e58a5`
- AE product-runtime image:
  `sha256:bac2519de7ac7975436659edd9c849ffc66f2780cc11e999be8d4cc4eb978b8b`
- current domain process count: `4`
- restart heartbeat renewed: `true`
- startup-token bootstrap repeated: `true`
- pre-activation and post-restart AE/WC/EOS queue residue: `0`
- isolated PostgreSQL schema residue: `0`
- remote provider contacted: `false`

The retained screen evidence is:

1. `01-platform-tenant-created.png`
2. `02-tenant-users-and-authorization.png`
3. `03-tenant-access-audit.png`
4. `04-tenant-safe-observability.png`
5. `05-ordinary-user-workspace.png`
6. `06-user-suspended.png`
7. `07-suspended-user-login-denied.png`
8. `08-post-restart-authority-and-audit.png`

## Non-Goals

- no remote generation, embedding, or reranking call;
- no browser-authored administrator scope list;
- no physical user deletion;
- no Platform Admin access to Tenant business content;
- no additional queue, table, or alternate deployment topology.
