# W80-CA00T.4 WC Blocking Routing and Reference Delivery

## Status

COMPLETE

## Scope

- added a provider-neutral EOS router that reads one frozen approval-line
  revision and its authoritative progress, then delivers only the current
  blocking gate to WC;
- mapped organization approval, direct consent, and role-pool consent to the
  existing WC `LEGACY_TARGETS`, `DIRECT_PRINCIPAL`, and
  `AUTHORITY_ROLE_POOL` contracts;
- preserved the functional OA authority role on direct consent entries so a
  named principal remains subject to fresh role and scope validation;
- admitted non-blocking `REFERENCE` participation through the existing WC
  ApprovalWorkItem/inbox persistence instead of adding a queue or table;
- made reference participation visible with `participation_type=REFERENCE`
  and no decision actions, while rejecting any decision attempt;
- derived deterministic WorkItem identities from Tenant, line revision, line
  type, and line order, so ACK loss, replay, and restart resolve the same
  persisted record;
- retained the existing atomic role-pool claim implementation and expanded the
  BUSINESS_FORMAL progress projection to the contracted nine blocking gates;
  and
- added fail-closed validation for revision identity/hash, frozen entry shape,
  progress drift, malformed WC acknowledgements, and dependency failures.

## Persistence And Ownership

EOS remains the owner of immutable policy and line revision evidence. WC owns
delivery, inbox projection, role-pool claim, decision, and decision outbox.
OA remains the fresh authority source. References are participation evidence,
not decisions: they are stored in `wc_approval_work_item`, are never claimable
or decidable, and do not participate in completion.

No new queue or participation table was introduced. Migration
`2576_eos_direct_consent_authority_role` preserves role evidence for named
consent, while `1009_wc_reference_participation_routing` admits the
non-blocking WC routing mode.

## PostgreSQL Checkpoint

The protected Checkpoint used the actual `nex_eos_test`, `nex_wc_test`, and
`nex_oa_test` databases and their owner accounts. It proved:

- exact migration inventory and database identity for all three services;
- immutable EOS policy and approval-line revision persistence;
- delivery of exactly one active role-pool gate and one reference item;
- exact replay after simulated ACK loss without duplicate WorkItems;
- concurrent role-pool claims with exactly one winner;
- claim restoration through a new repository instance after restart; and
- retained immutable EOS evidence plus removal of mutable WC smoke rows.

The test is
`tests/test_platform_mybee_w80_ca00t4_postgres.py` and is protected by
`NEX_MYBEE_W80_CA00T4_POSTGRES_SMOKE=1` plus the three test database URLs.

## Verification

- focused `.2`/`.3`/`.4` regression: `101 passed`;
- focused PostgreSQL Checkpoint: `1 passed`;
- new EOS WC router statement/branch coverage: `99%`;
- EOS Slice Gate: `3235 passed, 87 skipped`;
- EOS statement coverage: `96.81%` (prior `96.80%`);
- EOS branch coverage: `94.95%` (prior `94.92%`);
- WC Slice Gate: `784 passed, 28 skipped`;
- WC statement coverage: `97.28%` (prior `97.27%`);
- WC branch coverage: `94.13%` (prior `94.08%`);
- contract validation: PASS (`285` schemas, `324` examples, `261` negative
  examples, `10` OpenAPI documents);
- Golden Journey transition audit: PASS; and
- demo/product dependency audit: PASS.

Generated coverage reports are
`reports/quality/w80-ca00t4-eos-slice-gate.json` and
`reports/quality/w80-ca00t4-wc-slice-gate.json`.
