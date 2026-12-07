# W80-CA00Q.1C Initial Credential Bootstrap Activation

## Status

- Slice: `W80-CA00Q.1C`
- Status: `CLOSED`
- Parent Slice: `W80-CA00Q.1` remains `OPEN`
- Remote provider required: no

## Product Boundary

`TEST_MYBEE_001` must activate the first Tenant Admin and ordinary employee
credentials without calling the historical database seed helper. The protected
operation is bound to the credential bootstrap reference already recorded on
the authoritative OA Tenant membership. It is not a general password reset or
an unrestricted credential creation endpoint.

The caller must hold current `tenant.identity:admin` authority. OA verifies the
active subject and membership, the exact bootstrap reference, employee identity
uniqueness, and command replay semantics in one transaction. The initial
password is attached only after semantic command hashing, is stored only as an
Argon2 hash, and is excluded from command evidence, administrative events, and
responses.

## Implemented Boundary

1. OA exposes the protected product operation
   `POST /internal/v1/admin/tenants/{tenant_id}/users/{subject_id}/credential-bootstrap/activate`.
2. Tenant provisioning now persists the first administrator's
   `credential_bootstrap_ref` on membership metadata. The response and stored
   authority can no longer drift.
3. Tenant user creation already persists the same typed reference for ordinary
   users; both paths converge on one activation contract.
4. Activation rejects missing or inactive membership, reference mismatch,
   employee identity collision, an existing credential for another employee
   identity, cross-Tenant authority, and command semantic drift.
5. Exact command replay and a new command carrying the same bootstrap semantics
   return the existing active credential without changing the password hash.
6. No database migration, new table, queue, scenario-specific branch, Tenant
   constant, or employee fixture was added.

## Verification

- focused OA Tenant and user administration regression: `44 passed`
- canonical OpenAPI contract validation: `PASS`
- actual `nex_oa_test` PostgreSQL protected smoke: `PASS`
  - full OA migration inventory admitted in an isolated schema
  - first Tenant Admin and ordinary user activated through product services
  - two active credentials, two subjects, and two memberships verified
  - actual local login and `workspace:use` session authority verified
  - exact command replay and bootstrap semantic replay verified
  - raw initial password absent from credential rows and administrative evidence
  - isolated schema removed with `zero_residue=true`
- OA Slice Gate: `1358 passed, 15 skipped`
  - statement `96.37%`
  - branch `94.62%`, above the preceding `94.59%` baseline

## Parent-Slice Decision

The direct credential seed gap is closed. `W80-CA00Q.1` remains open until one
restart-safe installed composition invokes the existing Tenant provisioning,
business foundation, organization, employee directory, Role/Group, credential,
and login product paths and writes the `TEST_MYBEE_001` stage receipt.
