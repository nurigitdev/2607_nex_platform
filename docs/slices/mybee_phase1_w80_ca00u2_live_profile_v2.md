# W80-CA00U.2: Protected Live Profile v2 Contract and Admission

## Status

- State: CLOSED
- Date: 2026-12-14
- Database migration: none
- Product API change: none
- Runtime behavior change: protected acceptance input only
- Business-state mutation: none
- Remote provider: not required
- Next Slice: `W80-CA00U.3`

## Contract

`mybee_product_live_profile.v2` extends the protected live input contract with:

- ROUGH or ACCOUNT_DETAILED initial Project Budget intent;
- immutable approval, consent, and reference participant selectors;
- two-stage and three-stage Proposal expectations and rejection points;
- Project P&L period scope; and
- restart/replay, ACK loss, authority revocation, cross-Tenant, and zero-residue
  variants.

The committed example is synthetic. Credentials continue to use a separate
owner-only protected file, and the admission receipt includes aliases and
hashes only. Names, contact values, raw content, private objects, and secrets
are excluded.

## Compatibility

The v1 schema, hash domain, and v1 receipt shape remain unchanged for
historical reads and existing Q1-Q8 receipts. CA00U closure requires v2
explicitly; a v1 profile cannot satisfy the v2 acceptance boundary merely
because it is still readable.

## Semantic Admission

JSON Schema validation is followed by source-backed semantic checks:

1. organization parents and actor organizations resolve;
2. Project owner, manager, and member aliases resolve;
3. participant selectors resolve to an actor, position, or authority profile;
4. selectors are unique per line;
5. ROUGH Budget contains no Account detail;
6. ACCOUNT_DETAILED Budget has unique Account codes and exact line-sum parity;
7. two-stage and three-stage Proposal expectations cannot drift;
8. rejection points cannot exceed the decision line; and
9. the P&L period remains inside the Project operating period.

## Productization Decision

- The profile supplies protected test inputs, not product routing policy.
- Product code cannot depend on profile aliases, fixed actor counts, amounts,
  ratios, or Project counts.
- Authority remains resolved from current OA/EOS/WC product state.
- No schema field permits a test fixture to decide approval or Posting.
- W80-CA00U.3 may consume v2 for provisioning without changing a service DB.

## Verification

- v1/v2 profile admission and related Q1/Q8 regression: `61 passed`.
- v2 semantic fail-closed matrix: `12` drift variants passed.
- Contract validation: `286` schemas, `325` examples, `262` negative examples,
  and `10` OpenAPI documents.
- New v2 admission lines and branches: `100%` exercised; no missing v2 branch.
- Combined pre-existing checkpoint/admission harness focused coverage:
  statement `92.16%`, branch `82.64%`. The uncovered branches are unchanged
  checkpoint/file-error branches after the v2 section, not new profile logic.
- Product-service source coverage: unchanged; no product service was modified.
- Ruff: PASS.
- `git diff --check`: PASS.

## Closure

W80-CA00U.2 is CLOSED. The protected v2 profile is versioned, redacted,
hash-domain separated, semantically admitted, and registered in the canonical
contract inventory. Historical v1 admission remains exact and readable but
cannot satisfy a CA00U v2 requirement. W80-CA00U.3 may now reconcile
TEST_MYBEE_001 provisioning against this contract.
