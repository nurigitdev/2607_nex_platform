# W80-CA00X.1: Source Inventory And Unified Log Contract Freeze

## Goal

Freeze the source-backed operational-log baseline for all eight owner services
and every installed owner process before adding protected owner projections or
new instrumentation.

## Implementation

- Added the immutable inventory at
  `deployment/audits/mybee-w80-ca00x1-operational-log-inventory.v1.json`.
- Added a source-backed validator that reconciles the inventory with:
  - the shared `SERVICE_IDS` runtime contract;
  - the public `service_log_entry.v1` JSON schema;
  - owner migration files, retention registration, and emitter sources;
  - the canonical Compose process topology and bounded Docker logging policy;
  - the installed AG `api` source-mode selection and its current registry
    state.
- Reconciled the public service-log schema with the existing eight-service
  runtime contract by admitting `nex-wc`, `nex-eos`, and `nex-wa`.
- Froze seven record classes so structured operational logs cannot be confused
  with operational events, OA audit, business evidence, metrics, restricted
  diagnostic evidence, or Docker stdout/stderr.
- Froze the existing persisted v1 envelope, the additive target fields, and
  the payloads prohibited from normal operational logs.

## Source-Backed Findings

| Boundary | Frozen state |
| --- | --- |
| owner services | 8 |
| admitted service-log stores | 7 |
| owner retention routes | 6 |
| common protected owner query routes | 0 |
| current emitter source files | 11 |
| installed owner API/worker processes | 13 |
| canonical AG source mode | `api` |
| AG API-mode cross-service registry | missing |

The inventory deliberately records these known gaps:

1. the common owner list/detail projection is absent from all eight owners;
2. EOS has no admitted `service_log_entries` persistence or retention route;
3. WA has persistence but no retention route;
4. installed AG `api` mode does not yet construct the cross-service registry;
5. installed process instrumentation is incomplete; and
6. Tenant and canonical operation identities are not first-class v1 fields.

This Slice does not hide the gaps behind Docker logs or AG's test-only direct
PostgreSQL compatibility mode.

## Verification

Focused contract and shared-runtime regression:

```bash
./.venv/bin/pytest -q \
  tests/test_nex_ag_mybee_w80_ca00x1_operational_log_inventory.py \
  tests/test_nex_runtime_service_logs.py
```

Observed result after drift and helper-boundary coverage was added: `54 passed`.

Deterministic source inventory evidence:

```bash
./.venv/bin/python \
  scripts/quality/run_mybee_w80_ca00x1_operational_log_inventory.py \
  --summary \
  --output reports/mybee/w80-ca00x/ca00x1-operational-log-inventory.json
```

Expected summary:

```text
mybee_w80_ca00x1_operational_log_inventory=pass owners=8 stores=7 retention=6 emitters=11 gaps=7 issues=0
```

AG Slice Gate:

```bash
scripts/quality/run_slice_gate.sh \
  --service nex-ag \
  --test tests/test_nex_ag_mybee_w80_ca00x1_operational_log_inventory.py \
  --test tests/test_nex_runtime_service_logs.py \
  --coverage-target \
    scripts/quality/run_mybee_w80_ca00x1_operational_log_inventory.py
```

Observed result:

- regression: `2656 passed`;
- AG statement coverage: `99.07%`;
- AG branch coverage: `97.10%`;
- inventory validator statement coverage: `99.22%`;
- inventory validator branch coverage: `94.44%`;
- contract validation: `298` schemas, `325` examples, `262` negative
  examples, and `10` OpenAPI documents; and
- tiered quality gate: `PASS` (`6/6` commands).

## Decision Boundary

`W80-CA00X.2` requires an EOS service-log persistence migration before all
eight owners can expose one common protected projection. The CA00X design
explicitly requires a separate decision when an owner lacks an admitted store,
so `.1` closes with the gap visible and does not silently add that migration.
