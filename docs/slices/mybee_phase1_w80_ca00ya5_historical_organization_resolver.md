# W80-CA00Y-A.5 Historical Organization Resolver

## Status

- Slice: `W80-CA00Y-A.5`
- Status: `IMPLEMENTED_VERIFIED`
- Owner: `nex-eos`
- Public API or NSL activation: none

## Resolution Contract

- One server-provided `observation_time` selects unit, membership, and
  leadership history together.
- Stable `org_unit_id` identity is the only lineage key. Name or code matching
  never repairs a missing predecessor or parent.
- The result includes root, ordered ancestors, descendant subtree, roster,
  leadership assignments, completeness classes, and a semantic evidence hash.
- Membership kind selection is typed and bounded to PRIMARY/SECONDARY.
- Partial baselines before the requested observation fail with
  `HISTORICAL_ORGANIZATION_EVIDENCE_INCOMPLETE`.
- Missing or broken parent identity, future time, invalid selectors, and
  cross-Tenant lookups fail closed with typed errors.

## Security Boundary

This resolver returns historical observation evidence only. It grants no
current authority and is not exposed to the Web or NSL runtime in this Slice.
Fresh current OA and leadership authorization is added by `W80-CA00Y-A.6`.

## Verification

- Deterministic subtree, ancestor, roster, and leadership reconstruction.
- Exact query replay returns the same evidence hash.
- Partial pre-foundation, unknown identity, future-time, invalid-selector, and
  cross-Tenant denials are covered.
- Remote model providers are not used.
