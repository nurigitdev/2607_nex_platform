# W80-CA00I.7.4 Protected Repository and Database Guard Closure

## Status

COMPLETE

## Scope

- keep repository-protected tests outside the mixed queue;
- execute serial integration before serial protected repository tests;
- reject development databases and invalid test-database identities before
  protected pytest execution;
- keep database credentials and URLs out of evidence.

## Implementation

The Full post-mixed order is now fixed as:

```text
serial-integration -> repository-protected
```

`repository-concurrent` no longer appears in that serial phase because it is
part of the exact two-worker mixed queue. The Checkpoint Gate retains its prior
owner-first behavior and executes repository-concurrent serially.

Before a repository-protected lane starts, the runner scans its admitted test
sources for referenced `NEX_*_DATABASE_URL` keys and validates only active
values:

- PostgreSQL URL shape is required;
- a database ending in `_dev` is rejected;
- every `*_TEST_DATABASE_URL` target must end in `_test`;
- evidence records only the environment key and database name;
- absent values remain inactive and do not fabricate a database requirement.

Non-protected lanes receive `database_admission=NOT_REQUIRED` and cannot claim
protected database evidence.

## Exact-Head Guard Evidence

```text
repository_protected_tests=20
serial_integration_tests=229
repository_concurrent_tests=128
referenced_protected_database_envs=13
active_database_envs=0
database_admission=PASS
```

No development database was used or mutated. Actual PostgreSQL zero-residue
acceptance remains part of W80-CA00I.7.6.

## Verification

```text
./.venv/bin/pytest -q \
  tests/test_parallel_quality_gate.py \
  tests/test_tiered_quality_gate.py
65 passed in 1.00s
```

Focused tests prove:

- `_dev` targets fail closed;
- a test database URL not ending in `_test` fails closed;
- admitted `_test` targets pass without exposing credentials;
- non-protected lanes do not perform or claim database admission;
- mixed scheduling excludes repository-protected tests;
- serial protected execution remains after the complete mixed phase.

## Decision

The execution boundary is ready for same-revision timing and coverage parity.
No `nex_*_dev` database is an admitted Full Gate target. W80-CA00I.7.5 may now
compare the W80-CA00I.6 and W80-CA00I.7 profiles without weakening the serial
integration or protected closure.
