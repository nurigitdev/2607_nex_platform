# W80-CA00V.3 API-Only, WC-Only, and Process-Topology Boundary Guards

## Status

Closed on 2026-12-15.

## Decision

CA00V changes contract convergence and activation evidence, not the installed
process topology. The browser continues to call protected AE facades, NSL Tool
references remain limited to the frozen W70 inventory plus an explicitly
admitted W80 extension, and WC remains a coordination owner without an ERP
operation identity.

The existing installed processes are reused:

- AE API and Agent Runtime worker;
- WC API, assignment dispatcher, and event-delivery worker; and
- EOS API and outbox publisher.

No Product Operation service, process, worker, queue, daemon, image, or database
migration was introduced.

## Executable Guard

`scripts/quality/run_mybee_w80_ca00v3_boundary_guards.py` fails closed when:

- AE Web source calls an owner-service `/internal/v2` route or embeds EOS
  deployment details;
- an NSL source promotes an undeclared UI CRUD operation;
- a WC-only feature owns a canonical ERP operation identity;
- a required installed process is removed or its worker command drifts; or
- a CA00V-specific Product Operation process or worker appears.

The report is written to
`reports/quality/mybee-w80-ca00v3-boundary-guards.json` when requested.

## Verification

- focused boundary tests: `7 passed`;
- CA00V focused regression: `18 passed`;
- executable boundary audit: PASS (`193` browser sources, `10` NSL sources,
  `7` required existing processes, `0` issues);
- AE Slice Gate: `7799 passed`, `58 skipped`;
- statement coverage: `96.37%` (threshold `95.00%`);
- branch coverage: `94.29%` (threshold `94.00%`);
- contract validation, Golden Journey transition, demo/product dependency,
  and AE coverage-ownership audits: PASS;
- database migration: none
- remote provider: not required

## Handoff

W80-CA00V.4 may select and activate the first low-risk READ wave. It must keep
the menu path on the direct AE facade and add only the Agent-selectable NSL path
to the same owner-service handler.
