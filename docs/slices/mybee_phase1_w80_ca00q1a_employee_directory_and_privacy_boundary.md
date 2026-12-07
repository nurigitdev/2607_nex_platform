# W80-CA00Q.1A Employee Directory and Privacy Boundary

## Status

- Slice: `W80-CA00Q.1A`
- Status: `CLOSED`
- Parent Slice: `W80-CA00Q.1` remains `OPEN`
- Remote provider required: no

## Source Finding

OA is the identity and authorization source of record, but its Tenant user and
membership structures intentionally do not own employee display, organization,
position, responsibility, email, or phone data. Existing EOS organization
membership links a principal to an organization unit but cannot safely represent
the employee business profile required by `TEST_MYBEE_001`.

The historical M10 journey also provisions Legal Entity, COA, numbering,
approval policy, and related business master state through direct database seed
helpers. Those helpers remain test harness code and are not admissible as
W80-CA00Q product evidence.

## Implemented Boundary

1. Migration `2561_eos_employee_profile` adds one Tenant-scoped EOS employee
   business-profile table with `(tenant_id, subject_id)` identity, unique
   employee number, organization foreign key, bounded status, and no credential
   field.
2. EOS owns exact-create replay, semantic conflict rejection, Tenant-isolated
   lookup, and default contact redaction.
3. OA remains the owner of account status, credentials, session authority,
   Role, Group, scope, and authentication state.
4. Protected EOS API access reuses the federated Tenant organization authority
   boundary. AE exposes only a scoped facade and does not persist a duplicate
   profile.
5. Full contact values are never emitted by the PostgreSQL smoke receipt. Test
   profiles use synthetic `.invalid` addresses and are removed after the smoke.
6. The EOS and AE OpenAPI locks, W70 Tool admission attestation, D04/D12
   manifests, candidate release locks, and Foundation Gate receipt were
   deterministically reconciled after the additive API change. No Agent Tool
   inventory semantics changed.

## Verification

- focused Employee Directory and organization regression: `22 passed`
- W70 lock and representative runtime regression: `182 passed, 1 skipped`
- actual `nex_eos_test` PostgreSQL smoke: `PASS`
- EOS Slice Gate: `2801 passed, 78 skipped`
- EOS coverage: statement `96.81%`, branch `94.90%`
- AE Slice Gate: `7471 passed, 57 skipped`
- AE coverage: statement `96.40%`, branch `94.42%`
- contract validation and generated-release drift checks: `PASS`

## Parent-Slice Decision Boundary

`W80-CA00Q.1` cannot claim Tenant-to-`BUSINESS_READY` provisioning while the
runner directly seeds company business master data. The recommended product
boundary is a versioned and admitted `TenantBusinessFoundationProfile` selected
by identifier and digest. A protected idempotent provisioning coordinator would
compose existing EOS product services for Legal Entity, default NVT Project,
numbering, D12 WorkCodeSets, COA adoption, posting/FX/period prerequisites, and
approval policies. It must persist authoritative receipts, expose partial
progress, reject semantic drift, and contain no `VO00` or acceptance-specific
business values.

That profile/coordinator decision is intentionally not hidden inside this
Employee Directory Slice. It is the next entry decision for `W80-CA00Q.1`.
