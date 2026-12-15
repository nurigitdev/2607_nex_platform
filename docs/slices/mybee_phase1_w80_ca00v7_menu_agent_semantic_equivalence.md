# W80-CA00V.7 Menu and Agent Semantic Equivalence Acceptance

## Scope

This Slice proves semantic convergence for the first governed W80 WRITE:

- `FINANCE.VOUCHER_CANDIDATE.CREATE_V2`

The protected menu/API path continues to use `NexVoucherCandidateClient`, and
the Agent/NSL path continues to use the admitted
`HttpEosVoucherCandidateCreateAdapter`. The browser is not routed through NSL.
Both entry paths invoke the same EOS operation and owner-service handler.

No product handler, process, worker, queue, database table, migration, Skill
release, or deployment topology was added or changed. Remote model providers
are not required for this deterministic acceptance.

## Equivalence Contract

The acceptance freezes the following invariants:

- both paths use operation `FINANCE.VOUCHER_CANDIDATE.CREATE_V2`;
- both paths use `/internal/v1/finance/voucher-candidates`;
- the menu client emits an immutable command before Agent handoff;
- the command has the same tenant, company, Project, approved-document,
  preparer, line, evidence, business-operation, idempotency, and payload-hash
  lineage in both paths;
- EOS owns candidate/revision/outbox creation and exact replay;
- a first menu invocation may return `CREATED`, while the same command through
  the Agent adapter returns `REPLAYED` without creating a second business
  object;
- candidate, revision, outbox, and payload-hash receipts are identical across
  both entry paths; and
- the Agent path performs authoritative GET verification against the same EOS
  candidate and revision before returning success.

The interaction flow is intentionally not identical. Menu review and Agent
planning remain separate entry concerns; only the authoritative owner command
and result semantics must converge.

## Verification

- focused menu/Agent equivalence tests: `2 passed`;
- combined W80-CA00V.6/.7 and MyBee consumer regression: `162 passed`;
- actual `nex_eos_test` PostgreSQL exact-replay, immutability, and zero-residue
  smoke: `1 passed`;
- AE Slice Gate: `7,891 passed`, `58 skipped`; statement coverage `96.29%`,
  branch coverage `94.16%`;
- EOS Slice Gate: `3,280 passed`, `89 skipped`; statement coverage `96.73%`,
  branch coverage `94.56%`;
- contract validation: `292` schemas, `325` examples, `262` negative examples,
  and `10` OpenAPI documents;
- AE coverage ownership: `220` modules, `127` active imports, no ownership
  conflicts;
- golden-journey transition and demo/product dependency audits passed without
  findings.

The Starlette/httpx and SQLite datetime deprecation warnings remain
non-blocking and are covered by the existing compatibility backlog.

## Exit Decision

W80-CA00V.7 is complete. Menu/API and Agent/NSL entry paths converge on one
Canonical Owner-Service Operation Contract and Handler without duplicating ERP
business logic or changing installed process topology. W80-CA00V.8 may now run
the installed protected closure, restart/replay and residue checks, Repository
Full Gate, rollback reconciliation, and final As-Built freeze.
