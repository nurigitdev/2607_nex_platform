# W80-CA00T.1 Source and Migration Contract Closure

## Status

COMPLETE

## Scope

- audited the EOS approval-policy, approval-instance, scoped-approval, and
  Project-application approval persistence boundaries;
- confirmed that WC already owns direct/role-pool claim, decision, outbox/inbox,
  ACK, lease, and restart mechanics;
- introduced migration `2574_eos_approval_line_foundation` without a new queue
  or approval engine;
- separated organization `APPROVAL` and functional-authority `CONSENT` policy
  entries with independent line-local order;
- expanded the shared blocking execution ceiling from five to nine gates while
  enforcing four approval decisions and five consent gates;
- preserved historical approval-only reads and normalized legacy
  `AUTHORITY_ROLE` policy input to `CONSENT`;
- propagated immutable line identity into Project stage bindings and decisions;
- retained immutable Project binding and decision triggers; and
- updated direct-tamper regression tests to express the new consent contract
  instead of a fabricated organization position.

## Migration Decision

`stage_order` remains the compatibility/global blocking execution order.
`line_order` is the order within `APPROVAL` or `CONSENT`. Existing organization
rows become `APPROVAL`; existing authority-role rows become `CONSENT`. New
policy registration emits `eos_approval_policy.v2` and always binds line type,
line order, routing mode, and authority/position identity into the policy hash.

Reference recipients remain outside blocking stage persistence. Their policy,
frozen revision, and non-blocking WC delivery are implemented by later CA00T
Slices.

## Verification

- focused approval and composite-Budget regression: `138 passed, 2 skipped`;
- accounting/approval compatibility regression: `108 passed, 1 skipped`;
- EOS Slice Gate: `3140 passed, 87 skipped`;
- EOS statement coverage: `96.77%` (required `95.00%`);
- EOS branch coverage: `94.84%` (required `94.00%`);
- contract validation: PASS (`285` schemas, `324` examples, `261` negative
  examples, `10` OpenAPI documents);
- Golden Journey transition audit: PASS;
- demo/product dependency audit: PASS; and
- generated report:
  `reports/quality/w80-ca00t1-eos-slice-gate.json`.

Actual PostgreSQL migration, claim, and delivery smoke remains intentionally
scheduled for the CA00T Checkpoint Gate after W80-CA00T.4.
