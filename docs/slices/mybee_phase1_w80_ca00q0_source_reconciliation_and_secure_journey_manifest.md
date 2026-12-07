# W80-CA00Q.0 Source Reconciliation and Secure Journey Manifest

## Status

- State: CLOSED
- Date: 2026-12-07
- Database migration: none
- Product API or runtime change: none
- Business-state mutation: none
- Next Slice: `W80-CA00Q.1`

## Source Reconciliation

The existing W80-CA00M10 runner proved the installed Tenant-to-Journal path,
but its `_seed_business_master` and `_seed_existing_subject_credential`
helpers are smoke-fixture mechanisms. W80-CA00Q does not admit their output as
product provisioning evidence. Every authoritative business object claimed by
TEST_MYBEE_001 through TEST_MYBEE_008 must be created or changed through the
installed product contracts in its owning Slice.

The new source admission scans AE, EOS, OA, WC, WA, and MyBee product Python
code for `TEST_MYBEE_*` or CA00Q scenario residue. Tenant-, actor-, Project-,
outcome-, and scenario-specific behavior remains outside product runtime.

## Secure Manifest Contract

The protected profile contains stable aliases and non-secret provisioning
attributes only. It is validated by
`mybee_product_live_profile.v1.schema.json`, hash-bound with the shared
`nex_runtime.semantic_hashes` implementation, and admitted only from an
owner-only regular file. The initial password uses a different protected file
and never appears in the profile, receipt, checkpoint, report, or command
line.

The committed synthetic profile uses fictitious values. A negative contract
example proves that a profile containing a password is rejected. Real names,
contact values, and the supplied common password are not committed.

## Checkpoint Contract

`ProductLiveJourneyCheckpointStore` provides the reusable orchestration
boundary for the eight product scenarios:

1. stages are fixed in `TEST_MYBEE_001` through `TEST_MYBEE_008` order;
2. each stage is bound to the run manifest, Tenant, actor aliases, and semantic
   hash;
3. checkpoint writes use a process lock, atomic replacement, `fsync`, private
   directories, and private files;
4. exact completed replay returns the existing receipt;
5. retryable failure appends a new attempt while terminal failure cannot be
   reopened;
6. mismatched semantics, out-of-order execution, or malformed state fails
   closed; and
7. receipts reject secret, token, authorization, contact PII, raw prompt, and
   private object-reference keys.

Executable admission validates the protected VO00 profile and initializes an
empty checkpoint. It deliberately performs no Tenant, organization, user,
Project, approval, voucher, Journal, or P&L mutation.

## Verification

- Focused CA00Q.0 and predecessor regression: `39 passed`.
- Ruff: PASS.
- Contract validation: `283` schemas, `323` examples, `261` negative
  examples, and `10` OpenAPI documents.
- Source admission: PASS with eight canonical stages, legacy seed evidence
  denied, and zero business mutation.
- AE Slice Gate: `7,470 passed`, `57 skipped`; statement `96.40%`, branch
  `94.42%`.
- `git diff --check`: PASS.

The AE coverage is unchanged from the W80-CA00P closure baseline (`96.40%`
statement, `94.42%` branch). This Slice adds contracts, deployment
orchestration, and tests but changes no `services/nex-ae-api` product source,
so the Gate did not consume product coverage margin.

## Decision

W80-CA00Q.0 is CLOSED. The stateful journey now has a secure, resumable,
non-secret execution foundation, while all business provisioning remains the
responsibility of installed product APIs beginning with W80-CA00Q.1.
