# W80-CA00T.3 OA Candidate and Authority Resolution

## Status

COMPLETE

## Scope

- extended the OA membership boundary with a bounded, Tenant-scoped active
  subject inventory;
- derived role-pool candidates from fresh effective authorization rather than
  trusting a browser-supplied role or a direct membership snapshot alone;
- required an active OA subject, the requested effective role, and
  `approval:decide` scope before a role-pool candidate is admitted;
- bound every candidate projection to an OA authority hash and preserved
  group-derived effective roles;
- added the EOS authority resolver for requester, organization approval,
  direct consent, role-pool consent, and reference recipients;
- enforced active state, Tenant identity, requester/approver SoD, duplicate
  exclusion, bounded reference selection, and fail-closed malformed or
  unavailable authority responses;
- allowed a fresh direct-principal consent selection to specialize a frozen
  `AUTHORITY_ROLE` policy stage while preserving the policy role, order, and
  line identity; and
- exported typed authority request, resolution, selection, and error contracts
  through the `nex_eos` package boundary.

## Authority Ownership

OA remains the source of truth for identity activity, Role/Group-derived
effective authorization, decision scope, and authority revision. EOS owns the
document policy and immutable line revision. The EOS authority resolver
combines an organization-position candidate source with OA effective authority
evidence, but does not accept browser-authored authority or silently downgrade
a required consent gate.

The installed WC routing composition and actual direct/role-pool claim are
owned by W80-CA00T.4. This Slice freezes the authority evidence that WC must
consume; it does not create another queue or approval engine.

## Failure Semantics

- inactive, cross-Tenant, requester-duplicating, and non-candidate principals
  are denied;
- missing or ambiguous mandatory authorities are unavailable;
- malformed policy, selection, reference, hash, and time contracts are
  invalid;
- OA source failure and malformed authority revisions fail closed as
  unavailable; and
- stale authority produces a different authority/resolution hash and cannot be
  replayed as the former line revision.

## Verification

- focused authority resolution and normalization: `31 passed`;
- authority module statement coverage: `99.62%`;
- authority module branch coverage: `98.94%`;
- OA Slice Gate: `1370 passed, 15 skipped`;
- OA statement coverage: `96.42%`;
- OA branch coverage: `94.63%` (prior reference `94.59%`);
- EOS Slice Gate: `3202 passed, 87 skipped`;
- EOS statement coverage: `96.80%` (prior `96.77%`);
- EOS branch coverage: `94.92%` (prior `94.87%`);
- contract validation: PASS (`285` schemas, `324` examples, `261` negative
  examples, `10` OpenAPI documents);
- Golden Journey transition audit: PASS;
- demo/product dependency audit: PASS; and
- generated reports:
  `reports/quality/w80-ca00t3-oa-slice-gate.json` and
  `reports/quality/w80-ca00t3-eos-slice-gate.json`.

