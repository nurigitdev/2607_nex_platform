# W80-CA00Z-A.9H.4C Current Setup Authority and Period Completeness

- Status: `SOURCE_VALIDATED_PENDING_INSTALLED`; user approved correction and gates.
- R7 source: `7f102ea7ac56695fcaacad109d0fa382ceaae1c4`.
- No push. Parent A.9 remains `NOT_GRANTED`; Stage B remains `BLOCK`.

## Decision

Administrative schedule assignment and source-identity mapping require current
employee authority, not proof that the employee existed throughout today's
entire attendance window. A new employee's truthful partial-day receipt must
not prevent configuration. Conversely, approved historical membership must
never become present-day membership or current OA permission.

Reuse the existing context/workforce routes, v1/v2 typed receipts, native EOS
employee/company resolver, immutable history, HR command/replay identity and
existing setup stores. No new schema, migration, queue, process or provider.

1. EOS continues fresh OA actor/action authorization and current actor company
   resolution. For employee-scoped setup actions it additionally requires the
   target's ACTIVE employee profile and current native primary membership in
   the requested company. Include that current target binding in source hash
   provenance; governed historical input cannot substitute for it.
2. HR requires the exact employee and unchanged OA revision, a fresh receipt
   observation equal to its authorization check, today's company-local date,
   and a membership interval reaching that observation. Reject ended, stale,
   future, wrong-day, mismatched or missing point evidence before mutation.
3. Keep `history_complete` and `period_complete` truthful. Partial-day setup
   acceptance never marks either complete. Existing strict day, month-close,
   capacity and historical-period consumers remain unchanged.
4. Revalidate authority on replay. Command hashes and stored authority refs
   remain deterministic; current observations are not command identity.

## Verification Order

1. Focused current-point setup refusal/replay tests and real OA/EOS/HR component
   transport tests. Disposable input fixtures are not installed authority proof.
2. Existing H.1-H.4B, setup, day/month, owner-client and workforce regressions;
   preserve HR statement 98% / branch 96% and existing EOS thresholds.
3. Validated-source commit, clean-source OCI/Compose, actual nine-database H.4
   installed re-entry. Require independent approval and real worker delivery,
   PostgreSQL assertions, numbered screenshots, DEBUG evidence and cleanup.
4. Fresh canonical two-lane `ca00i7` Full Gate with 300-second warm-up and
   unchanged aggregate 96% / 94% floors. The interrupted pre-H.4C Full Gate
   (exit 130) and its partial coverage are not reused or treated as PASS.

Stop and record any new product boundary; never inject authority, manually
deliver approval events or mutate installed business state via SQL.

## Source Evidence

- Current-point setup, real OA/EOS/HR transport, H.3 receipt and historical
  resolver regression: 111 passed; `w80-ca00za9h4c-focused-r3.xml`.
- H.1/H.2/H.4A/H.4B and installed runner compatibility: 124 passed;
  `w80-ca00za9h4c-compatibility-r2.xml`.
- HR Slice Gate: 699 passed, 16 existing PostgreSQL opt-in skips; statement
  99.58%, branch 98.33%. Changed setup module is 100% statement/branch.
  `reports/quality/w80-ca00za9h4c-hr.coverage.json`.
- Partial-day setup/restart/replay succeeds with truthful incomplete flags.
  Strict period-close receipt consumption still rejects the same partial day.
  Ended membership, company transfer, suspended target, current OA revocation,
  other Tenant, stale/future/ended/missing point evidence and midnight drift
  fail closed. Approved historical input does not revive native membership.
- Ownership inventory: 2,127 files; resolved missing/duplicate zero. Existing
  ownership rules, immutable locks, receipt schemas and API contracts unchanged.
- Component clocks and in-memory stores are test inputs only. Installed
  acceptance uses actual clocks, signed services and isolated PostgreSQL.
- EOS Slice Gate: 3,796 passed, 93 existing opt-in skips; statement 96.74%,
  branch 94.06%, unchanged 95%/94% floors.
  `reports/quality/w80-ca00za9h4c-eos.coverage.json`.
- Both Slice Gates pass schema/example/OpenAPI checks and product/fixture
  dependency audits. Ruff and whitespace checks pass.
- Clean-source packaging, installed re-entry and fresh Full Gate remain
  pending; source tests do not grant installed or parent acceptance.
