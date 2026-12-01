# W80-CA00M.9A Administrative Session Authority Projection Closure

**Status:** COMPLETE / INSTALLED JOURNEY READY

**Date:** 2026-12-01

**Parent:** W80-CA00M.9

## Decision

OA remains the sole source of truth for human session authority. The browser
submits identity credentials and may optionally request a bounded subset, but
it does not choose an administrative role or broad scope set.

Human authority uses these canonical forms:

- bounded two-part capability: `namespace:action`, for example
  `workspace:use` and `approval:decide`;
- domain authority: `domain:resource:action`, for example
  `tenant:identity:admin` and `platform:operations:control`.

The former `domain.resource:action` form is not emitted in new human sessions,
canonical service-token seeds, or OpenAPI contracts. It remains only as an
admitted compatibility alias at the OA administration transport boundary for
already-issued service tokens. `service:call` remains a service-principal scope
and is never granted to a human authority profile.

## Effective Session Projection

When `requested_scopes` is absent, OA resolves the current active membership,
Tenant Role/Group assignments, and active `oa_platform_grant` rows on the
server. The resulting scope and role set, including Platform Admin authority,
is bound into the issued session revision hash.

An explicit scope request is still accepted only when it is a subset of that
effective authorization. The AE Web login adapter omits the scope request, and
the AE login facade preserves this omission instead of silently inserting
`workspace:use`.

Platform grants, Tenant Role/Group mutations, and user suspension revoke
affected active sessions. A new login is therefore required before changed
authority becomes usable. Suspension remains soft and preserves identity,
business, and audit lineage.

## Human Authority Profiles

Tenant user creation accepts one bounded `authority_profile`:

| Profile | Purpose | Privileged authority |
| --- | --- | --- |
| `ORDINARY_USER` | general employee | none |
| `BUSINESS_APPROVER` | business document approver | `approval:read`, `approval:decide` |
| `ACCOUNTING_APPROVER` | accounting approver | approval plus Journal/allocation approval scopes |
| `TENANT_OPERATOR` | Tenant-safe operator | Tenant observe/read scopes only |
| `TENANT_ADMIN` | Tenant identity and authorization administrator | canonical Tenant administration scopes |

All profiles retain `workspace:use` and the existing bounded employee product
baseline. Business and accounting approval remain separated for SoD. A
business approval profile does not receive `finance:journal:approve`.

`PLATFORM_ADMIN` is intentionally not a Tenant user-create profile. Platform
authority can be established only by the protected installation/bootstrap
grant flow and active `oa_platform_grant` records.

Business approver capability is an OA admission fact. Amount-tier and
organizational approval position remain EOS/WC business-authority facts; this
Slice does not collapse those domains into OA.

## Persistence and Compatibility

Migration `2560_oa_administrative_session_authority` performs no table
creation. It canonicalizes existing Platform grant, Tenant membership, and
Tenant role scope strings. Existing dotted service-token claims are accepted
only by explicit aliases on protected OA administration routes, while canonical
startup trust and OpenAPI emit only the colon form.

The AE administration facade and application shell consume only canonical
human scopes. The Tenant user form exposes the bounded profiles rather than a
free-form scope list.

## Verification

Completed focused evidence:

- OA/AE/AG authority and login regressions: `114 passed`;
- dedicated `.9A` authority tests: `4 passed`;
- AE Web React administration/login tests: `23 passed`;
- AE Web non-React regression: `419 passed`;
- TypeScript `tsc --noEmit`: passed;
- Python compile admission for OA, AE, and AG: passed.

Protected PostgreSQL evidence completed against `nex_oa_test`:

- migration `2560_oa_administrative_session_authority`: applied;
- scope-omitted Platform Admin login: passed;
- scope-omitted first Tenant Admin login: passed;
- explicit allowed subset and unauthorized Platform subset: passed;
- Platform grant and user suspension session revocation: passed;
- accounting-approver profile admission: passed;
- isolated schema cleanup: zero residue.

The canonical installed `.9` runner is now source-admitted and will provide the
separate Compose restart and Playwright evidence.

## Non-Goals

- no browser-authored administrator scope list;
- no Platform Admin assignment through Tenant administration;
- no new queue or database table;
- no inference of approval position from an OA profile;
- no physical deletion of users or authorization history;
- no broad wildcard or `admin:all` scope.
