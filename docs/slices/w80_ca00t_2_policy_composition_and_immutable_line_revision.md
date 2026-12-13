# W80-CA00T.2 Policy Composition and Immutable Line Revision

## Status

COMPLETE

## Scope

- added migration `2575_eos_approval_line_revision` with immutable approval-line
  revision and entry storage;
- froze approval, consent, and reference entries under one document revision,
  policy revision, requester authority snapshot, and semantic hash;
- retained one global blocking execution order while preserving independent
  line-local order;
- enforced four approval decisions, five consent gates, and five non-blocking
  references;
- required approval and consent entries to remain blocking and references to
  remain non-blocking at both application and database boundaries;
- required manual-change reason evidence exactly when an entry is manually
  changed;
- rejected requester self-approval, duplicate blocking principals, duplicate
  consent roles, non-contiguous orders, stale policy hashes, and policy/line
  mismatches;
- preserved exact replay and rejected changed replay or duplicate document
  revision semantics; and
- exposed the new repository and typed inputs through the `nex_eos` public
  package contract.

## Persistence Decision

`eos_approval_line_revision` is the immutable header for one submitted document
revision. `eos_approval_line_entry` contains the three line types. Approval and
consent entries bind global `execution_order`; reference entries never have an
execution order and cannot block finalization. PostgreSQL triggers reject
updates and deletes for both tables.

The revision semantic hash binds document identity and hash, policy identity
and hash, requester and organization-authority hash, every line entry, routing
identity, manual-change evidence, and creator identity. The browser does not
author this hash or the final blocking order.

Actual OA candidate resolution and fresh authority evidence remain owned by
W80-CA00T.3. Actual PostgreSQL migration/claim/delivery smoke remains scheduled
for the Checkpoint Gate after W80-CA00T.4.

## Verification

- focused CA00T.1/CA00T.2 tests: `39 passed`;
- focused approval compatibility regression: `157 passed` before coverage
  hardening;
- EOS Slice Gate: `3172 passed, 87 skipped`;
- EOS statement coverage: `96.77%` (required `95.00%`, prior `96.77%`);
- EOS branch coverage: `94.87%` (required `94.00%`, prior `94.84%`);
- contract validation: PASS (`285` schemas, `324` examples, `261` negative
  examples, `10` OpenAPI documents);
- Golden Journey transition audit: PASS;
- demo/product dependency audit: PASS; and
- generated report:
  `reports/quality/w80-ca00t2-eos-slice-gate.json`.
