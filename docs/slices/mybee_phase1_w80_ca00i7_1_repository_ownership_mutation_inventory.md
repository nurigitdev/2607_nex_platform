# W80-CA00I.7.1 Repository Ownership and Mutation Inventory

## Status

COMPLETE

## Scope

- preserve the admitted W80-CA00I.6 execution order;
- inspect every `REPOSITORY_UNOWNED` test without granting concurrent
  execution;
- record source digest, owner hints, and mutable-resource risk signals;
- provide deterministic evidence for the explicit manifest introduced by
  W80-CA00I.7.2.

## Implementation

`scripts/quality/run_parallel_quality_gate.py` now emits a
`repository_risk_inventory` for every serial-repository assignment. Each entry
contains:

- repository-relative path;
- semantic source digest;
- service owner hints derived from source references;
- database, migration/reset, Docker/Compose, shared port/daemon,
  browser/screenshot, remote provider/live, process/restart, and shared report
  signals;
- an unconditional `manual_review_required=true` marker.

The observations are diagnostic. They do not alter the assignment lane or
admit a test concurrently. Aggregated signal and owner-hint counts are included
in the inventory receipt and its stable digest.

## Exact-Head Inventory Evidence

```text
revision=9bd37cc0460f4b98f845abc745eaa21d46574040
test_file_count=1931
source_unowned_count=324
source_multi_owned_count=78
resolved_missing_count=0
resolved_duplicate_count=0
inventory_digest=sha256:48add5ce5a025cdeba6988c5c88f2aabcf4eeee26e78eb278104855bae153d2e
```

Risk signals are overlapping observations, not mutually exclusive classes:

| Signal | Files |
| --- | ---: |
| `REPORT_OR_SHARED_ARTIFACT` | 214 |
| `DATABASE_REFERENCE` | 84 |
| `REMOTE_PROVIDER_OR_LIVE` | 67 |
| `SHARED_PORT_OR_DAEMON` | 59 |
| `PROCESS_OR_RESTART` | 36 |
| `MIGRATION_OR_RESET` | 16 |
| `DATABASE_MUTATION` | 13 |
| `BROWSER_OR_SCREENSHOT` | 7 |
| `DOCKER_OR_COMPOSE` | 4 |

Owner hints also overlap because historical closure tests frequently inspect
more than one service:

| Owner hint | Files |
| --- | ---: |
| `nex-cx` | 84 |
| `nex-runtime` | 68 |
| `nex-mo` | 51 |
| `nex-ae-api` | 49 |
| `nex-ag` | 44 |
| `nex-eos` | 43 |
| `nex-oa` | 34 |
| `nex-wc` | 28 |
| `nex-wa` | 6 |

Evidence is stored at:

`reports/quality/parallel/w80-ca00i7-1-inventory-20261207/inventory.json`

## Verification

```text
./.venv/bin/pytest -q tests/test_parallel_quality_gate.py
32 passed in 0.73s

./.venv/bin/python scripts/quality/run_parallel_quality_gate.py \
  inventory --tier full \
  --output reports/quality/parallel/w80-ca00i7-1-inventory-20261207/inventory.json \
  --summary
parallel_quality_inventory=pass tier=full tests=1931 \
  source_unowned=324 source_multi_owned=78 \
  resolved_missing=0 resolved_duplicate=0
```

## Decision

Keyword evidence is useful for review but too conservative and overlapping to
authorize concurrency. W80-CA00I.7.2 must introduce an explicit canonical
owner/risk manifest. Until that manifest is admitted, all `324` tests remain in
the existing serial-repository lane.
