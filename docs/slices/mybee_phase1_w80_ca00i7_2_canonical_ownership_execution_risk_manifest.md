# W80-CA00I.7.2 Canonical Ownership and Execution-Risk Manifest

## Status

COMPLETE

## Scope

- freeze an explicit classification for all `324` repository-unowned tests;
- fail before pytest for missing, duplicate, stale, or invalid entries;
- move single-service historical tests into owner lanes;
- keep the new repository-concurrent class serial until W80-CA00I.7.3.

## Canonical Manifest

The admitted manifest is:

`scripts/quality/repository_test_ownership.v1.json`

Each entry freezes:

- repository-relative test path;
- semantic source digest;
- execution class;
- owner when the class is `OWNER_SERVICE`;
- observed risk signals;
- reviewed classification rationale.

The inventory builder rejects:

- an unowned test absent from the manifest;
- duplicate or stale manifest paths;
- unsupported classes or service owners;
- non-null owners outside `OWNER_SERVICE`;
- missing rationale;
- source or risk-signal drift.

Checkpoint inventory may consume the Full manifest subset. Full inventory is
the stale-path authority and requires every manifest path to remain a current
repository-unowned test.

## Frozen Classification

| Execution class | Reconciled files |
| --- | ---: |
| `OWNER_SERVICE` | 101 |
| `REPOSITORY_CONCURRENT` | 128 |
| `SERIAL_INTEGRATION` | 75 |
| `REPOSITORY_PROTECTED` | 20 |
| **Total** | **324** |

The resulting Full inventory is:

| Lane | Files |
| --- | ---: |
| `nex-ae-api` | 443 |
| `nex-ag` | 209 |
| `nex-cx` | 276 |
| `nex-eos` | 148 |
| `nex-mo` | 137 |
| `nex-oa` | 136 |
| `nex-runtime` | 132 |
| `nex-wa` | 34 |
| `nex-wc` | 39 |
| `serial-integration` | 229 |
| `repository-concurrent` | 128 |
| `repository-protected` | 20 |

## Evidence

```text
revision=2372735c (implementation worktree base)
test_file_count=1931
source_unowned_count=324
source_multi_owned_count=78
resolved_missing_count=0
resolved_duplicate_count=0
repository_manifest_digest=sha256:45d27cb0f19199507edd78f9f65760b675ff54deeefb5400d43f258909d07873
inventory_digest=sha256:46378f1cf8adf3be9a1bebd496d4cc8e2b195945bd888b43e9b45c0770185f6a
```

Evidence path:

`reports/quality/parallel/w80-ca00i7-2-manifest-20261207-r2/inventory.json`

## Verification

```text
./.venv/bin/pytest -q tests/test_parallel_quality_gate.py
34 passed in 0.72s

./.venv/bin/python scripts/quality/run_parallel_quality_gate.py \
  inventory --tier full \
  --output reports/quality/parallel/w80-ca00i7-2-manifest-20261207-r2/inventory.json \
  --summary
parallel_quality_inventory=pass tier=full tests=1931 \
  source_unowned=324 source_multi_owned=78 \
  resolved_missing=0 resolved_duplicate=0
```

## Decision

The manifest is now the canonical owner and execution-risk authority for tests
that filename profiles do not own. Automatic source signals remain review
evidence and cannot change an admitted class. W80-CA00I.7.3 may schedule the
`repository-concurrent` lane inside the existing two-process budget; integration
and protected classes remain serial.
