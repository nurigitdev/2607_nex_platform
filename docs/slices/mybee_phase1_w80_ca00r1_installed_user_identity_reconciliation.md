# W80-CA00R.1 Installed OA/EOS User Name Reconciliation

**Status:** CLOSED

## Scope

- added protected OA Tenant-user read projection so an installed reconciliation
  can obtain the authoritative subject revision;
- added EOS Employee Directory single-profile read and optimistic-version
  display-name update;
- exposed both contracts through the AE administration facade and Web client
  port;
- changed TEST_MYBEE_001 provisioning from create-only behavior to idempotent
  OA/EOS identity reconciliation;
- verified that protected profile names converge without deleting users,
  memberships, credentials, Employee Directory profiles, or business history.

## Product Boundaries

- OA remains identity and browser display-name authority.
- EOS remains Employee Directory business-profile authority.
- employee number and subject identity are immutable during name correction.
- direct SQL mutation and delete/recreate correction are prohibited.
- EOS contact values remain masked by default and are not included in the
  reconciliation receipt.
- updates require the current OA subject revision and EOS profile version.

## Verification

```text
pytest focused OA/EOS/AE administration and Employee Directory
  36 passed

pytest TEST_MYBEE_001 provisioning contract
  14 passed

vitest administrationClientPort
  3 passed

TypeScript typecheck
  PASS
```

The actual PostgreSQL installed reconciliation remains part of W80-CA00R.6 so
that identity, session projection, Account semantics, and headed evidence are
proved against one exact release set.

