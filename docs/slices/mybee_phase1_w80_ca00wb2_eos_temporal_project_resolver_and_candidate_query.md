# W80-CA00W-B.2: EOS Temporal Project Resolver And Candidate Query

## Status

- State: COMPLETE
- Parent: `W80-CA00W-B`
- Owner service: NeX-EOS
- DB migration: none
- Public route activation: deferred to `W80-CA00W-B.4`

## Scope

This Slice adds the owner-service resolver and bounded candidate query required by
temporal Project discovery. It does not expose candidate rows to a caller before
the OA batch decision introduced in `W80-CA00W-B.3`.

## Product Contract

1. Project identity is Project Code first. An exact case-insensitive name query is
   supported only when it resolves to one Project; ambiguity fails closed.
2. Temporal selectors support `CURRENT`, `AS_OF`, `DATE_RANGE`, `FISCAL_YEAR`,
   and `FISCAL_MONTH` in the tenant business timezone.
3. Status values are explicit. `HOLD` maps to canonical `INACTIVE`; ambiguous
   `CLOSE` is rejected rather than guessed.
4. Candidate discovery starts from immutable
   `eos_project_membership_history`. Membership evidence for a bounded candidate
   set is resolved in one query rather than an N+1 scan.
5. Historical Project state is reconstructed from retained and hash-verified
   `PROJECT_LIFECYCLE_CHANGED` outbox evidence. A legacy Project without that
   evidence is omitted with `INCOMPLETE_LIFECYCLE_EVIDENCE` diagnostics.
6. Pagination is stable by Project Code and protected with an HMAC cursor bound to
   tenant, subject, selector hash, authority revision, and the signed `CURRENT`
   snapshot timestamp.
7. Diagnostics contain a Project Code hash, not a raw unauthorized Project Code.
8. No new process, queue, table, service image, scenario fixture, or network mock
   was introduced.

## Implementation

- `services/nex-eos/nex_eos/project_temporal_query.py`
  - selector normalization and validation
  - exact Project resolver
  - bounded candidate repository
  - lifecycle evidence reconstruction and drift detection
  - authority-bound stable cursor
- `services/nex-eos/nex_eos/project_membership_history.py`
  - bounded multi-Project membership evidence resolver
- The module remains an internal owner-service boundary until the public route and
  OA-filtered projection are activated in `.4`.

## Verification

- Focused unit/integration:
  - `17 passed, 1 protected test skipped`
- Actual PostgreSQL protected smoke:
  - database identity: `nex_eos_test / nex_eos_user`
  - migration head: `2577_eos_project_membership_history`
  - actual JSONB lifecycle filtering, historical membership, deterministic cursor,
    authority drift rejection, and zero-residue schema removal
  - result: `1 passed`
- EOS Slice Gate:
  - `3309 passed, 90 skipped`
  - statement coverage: `96.65%` (minimum `95.00%`)
  - branch coverage: `94.35%` (minimum `94.00%`)
  - contract validation: PASS (`292` schemas, `325` examples, `262`
    negative examples, `10` OpenAPI documents)
  - Golden Journey transition audit: PASS
  - demo/product dependency audit: PASS
- Static checks:
  - `ruff check`: PASS
  - `py_compile`: PASS

## Deferred Boundary

The result remains an internal candidate projection. `W80-CA00W-B.3` must bind a
bounded OA historical decision batch and issue the authority revision consumed by
the cursor. `W80-CA00W-B.4` may expose only OA-admitted rows and must strip the
internal Project UUID from the user-facing projection.
