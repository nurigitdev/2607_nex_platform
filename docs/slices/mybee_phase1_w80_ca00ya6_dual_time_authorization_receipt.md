# W80-CA00Y-A.6 Dual-Time Authorization Receipt

## Status

- Slice: `W80-CA00Y-A.6`
- Status: `IMPLEMENTED_VERIFIED`
- Owners: `nex-oa` current authority, `nex-eos` organization evidence
- Public Web or NSL activation: none

## Product Boundary

- OA `effective_authorization()` is reused for current active identity, Tenant,
  scope, and authorization revision.
- EOS derives the current leadership root from the active position assignment;
  a caller cannot supply or revive a historical leader scope.
- The historical resolver then observes that stable root identity at the
  requested time.
- The short-lived receipt binds current authority, current leadership
  assignment/version, graph digest, roster digest/count, query digest, and
  historical completeness.
- The receipt is explicitly non-bearer and read-only. Raw roster identities
  remain in protected evidence and are not embedded in the receipt.
- Receipt consumption revalidates current OA revision and EOS leadership, so
  suspension, scope removal, or leadership change denies immediately.

## Verification

- Fresh current authority plus historical evidence succeeds deterministically.
- OA revision change invalidates an already issued receipt.
- A former historical leader cannot obtain current observation authority.
- Missing scope and query-digest tampering fail closed.
- Remote model providers are not used.
