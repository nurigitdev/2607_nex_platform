# R14-S05 — Shadow Acceptance Report

Date: **2026-12-11 (Asia/Seoul)**. Decision: **ACCEPTED for the R14 qualified
scope**. Unresolved P0 **0**, unresolved P1 **0**, externally relevant unapproved
semantic differences **0**. R14's entry criteria for the separate R15-S01 Slice
are met. Default backend selection is still Python; R15 has not started.

[Machine-readable report](r14-shadow-acceptance.json) ·
[Bounded performance observations](r14-shadow-performance.json)

## Scope and immutable identities

This report assembles the READ comparisons, WRITE before-dispatch comparisons
and protected native WRITE evidence from R14-S02/S03/S04, then revalidates the
same original executables on Linux and Windows. It adds documentation only.
All 25 READ, 28 WRITE Shadow and 267 protected host owned input hashes match
their exact producers. All 50 existing Platform lock/reference files remain
byte-identical. No original artifact is rebuilt or relabeled.

| Input | Fixed identity |
| --- | --- |
| Behavioral Oracle | `28a949ec96581cbdc52c8133527b23bb5b72ee0a` |
| Frozen Rust Core | `8352c9eefd89d28ca242198fc2d14316a342b5fd` |
| Parity lock SHA-256 | `0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074` |
| NSL evidence/CI HEAD | `3100ccf58ff70658e3bc08f4670af2f9895ad8ae` |
| Platform qualification HEAD | `70fc0f93111ea115d3496b1b0e6faf138dc2fd83` |
| Platform Primary wheel | `d53658e`, SHA-256 `a89ce5fde1a32749565ba0906a2f1faf1d440ff6db2dfc07c0b2a581378507cb` |

The Platform-admitted Primary wheel is distinct from the preserved Behavioral
Oracle. Exact Oracle source bytes, frozen snapshots, corpus, dependencies and
parity policy remain unchanged. The existing parity lock validator passes.

## READ comparisons

NSL 0.1 and 0.2 execute Python Primary and the original Rust READ host with the
same principal, scopes and context. Scope-admitted attempts perform one independent
READ in each runtime; absent execution/declared READ scopes dispatch no provider.
Typed/classified values,
completeness, status, diagnostics, CHECK/resource evidence and complete provider
authority bindings match. Both fixed signed Oracle Result envelopes match
their original bytes and SHA-256.

The semantic view excludes only runtime schema version, execution identity
(validated independently), and observation-specific provenance. Full provider
authority bindings remain in comparison; provider-level denial is itself compared.

Fresh original-artifact CI passes **122 tests on each OS**. Tests include
success, absent READ/execute scopes, CHECK/provider failures, cancellation,
credential/identity/tenant/contract rejection and actual EOS HTTP GETs over its
SQLite repository with current OA authorization. Deliberate data drift is an
expected MISMATCH detection control and never replaces Primary output. The
READ host has no WRITE port. See [R14-S02](../../docs/slices/r14_s02_read_shadow.md).

## WRITE before-dispatch comparisons

The frozen Rust host recomputes the original READ/CHECK prefix and compares the
complete CREATE/CREATE_DRAFT/UPDATE request, including argument envelopes,
identities, approval, policy, preconditions, intent, retention and reservation.
The approved observation occurs after Primary execution using recorded READs
and original evaluation time. It neither changes Primary results/exceptions
nor triggers a retry. A blocked candidate is explicitly non-executable.

The **24 fixed Oracle observations** contain six exact REUSED/PENDING cases
under the existing `R8-S04-RESERVATION-DISPOSITION` policy. They remain
APPROVED_DIFFERENCE, with exact native guards and independently built comparison
models required. They are not relabeled as CREATED preparations. All other
observations must match their expected pass or rejection behavior.

Fresh original-artifact CI passes **115 tests on each OS**. Shadow live WRITE,
reservations, claims, evidence writes and automatic retries are all **0**.
See [R14-S03](../../docs/slices/r14_s03_write_shadow.md).

## Protected test-environment WRITE

The test-only host alone dispatches native business WRITE. Actual EOS HTTP
applications run through ASGI with PostgreSQL transactions and actual OA/WC
services. Ten protected cases cover Voucher Draft CREATE; Project creation via
the current Application/committee/materialization workflow; deactivate;
membership ADD/ADD_MANY/REMOVE; suspend/cold/duplicate resume; duplicate
idempotency/payload conflict; response loss after real commit; verification
mismatch/revocation; evidence-storage failure; policy drift; and trust failure.

Direct Project CREATE remains the HTTP410 retirement negative. No legacy flag
is enabled. Successful native dispatch calls its provider once; pre-dispatch
failures call it zero times. Commit uncertainty retains the actual business
state and yields UNKNOWN_COMMIT_STATE / RECONCILIATION_REQUIRED. Verification
failure retains COMMITTED. Automatic WRITE retries and parallel Python Primary
business dispatches remain **0**. Checkpoints/claims and requested/outcome
receipts preserve complete identity/hash binding.

Fresh original-artifact Linux admission passes **217 tests**, including the ten
actual PostgreSQL cases. Windows passes **207**, with those ten explicit skips;
its portable and original executable checks are not claimed as PostgreSQL
acceptance. Historical fixed-Oracle comparison includes nine fixed plus nine
fresh Linux captures. Each case asserts expected state before removing only its
owned schemas; fresh Linux CI container/volume removal receipts were verified.
See [R14-S04](../../docs/slices/r14_s04_protected_write.md).

## Known exceptions, defects and acceptance gates

Frozen Core compiler/runtime/security policy snapshots remain hash-identical.
The JSON report includes their existing boundary rules, checkpoint Base64
environment exception and approved POSIX/ZIP fixture collection rules. It also
records the earlier R14 approvals: credential-screened provider errors, separate
host/API ownership, observational WRITE timing, test-only durable ports, the
current Project workflow, original evidence TTL with one-use policy snapshot
revalidation, and the separate AE test schema installer. **This report adds no
semantic exception.**

Resolved observations include missing historical unit inputs, historical wheel
reproduction, Windows fixture paths/EOL/socket behavior, ordinary migration
inventory conflict and exact Oracle Git blob materialization. Their resolution
commits are listed in the JSON. Failed producer candidates were never admitted.
Both repositories' open issue searches returned zero at the recorded snapshot.
The explicit R14 unresolved defect list and unapproved-difference list are empty.
Injected mismatches/failures demonstrate detection and are not unresolved defects.

| Required gate | Observed | Result |
| --- | --- | --- |
| Unresolved P0 | 0 in reviewed R14 scope | PASS |
| Unresolved P1 | 0 in reviewed R14 scope | PASS |
| Externally relevant unapproved semantic difference | 0; existing approvals remain explicit | PASS |

## Quality, coverage and Linux/Windows CI

Fresh Platform Checkpoint: **23,527 passed, 0 failed,
202 skipped**; all six commands pass. Aggregate statement
**98.29%**, branch **96.79%**; all thirteen
explicit R14 production Python scopes individually meet unchanged 95%/94%.
Skipped protected scenarios are supported separately by the Linux admission
above. Contracts and existing journey/dependency audits pass.

NSL local quality ran exactly once: **2,391 passed**, statement **99.28%**,
branch **98.11%**. Fresh NSL Python CI passes on Linux (**99.27% /98.08%**) and
Windows (**99.29% /98.14%**), 2,391 tests each. No threshold was changed.

| Rust measurement scope | Statement | Branch | Evidence |
| --- | --- | --- | --- |
| Frozen Core | **99.00%** | **98.03%** | Fresh qualified Linux measurement; portable inputs and full quality checked on both OS |
| read host | 95.33% | 95.83% | Original qualified producer; source bytes revalidated |
| write host | 95.60% | 95.16% | Original qualified producer; source bytes revalidated |
| protected host | 95.12% | 94.07% | Original qualified producer; source bytes revalidated |

Statement is the qualified LLVM executable-line proxy. Core counts are
22,532/22,759 and 3,084/3,146; all reports have zero LLVM warnings. Platform
host scopes include every production `src/*.rs` file without exclusions and
retain the frozen per-executable build-ID/definition-location collector. Their
denominators are separate; these are not independent Windows instrumentation
measurements. Exact source hashes support reuse of the original host reports.

* [Fresh Core Rust quality / qualified coverage](https://github.com/nurigitdev/2608_nsl/actions/runs/48670858958)
* [Fresh NSL Python quality](https://github.com/nurigitdev/2608_nsl/actions/runs/48670863855)
* [Fresh original READ admission](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48670869005)
* [Fresh original WRITE Shadow admission](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48670874187)
* [Fresh original protected WRITE admission](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48670878826)

All five workflows complete successfully; original source commits, current
qualification commits, run/job/artifact IDs, ZIP digests and source bindings are
explicit in the JSON. A later report-only commit does not relabel tested code.

## Performance observations

One warmup and ten measured fresh cases per group use the original admitted
Linux release executables. The metric includes the whole Python Primary plus
Shadow comparison and process startup, excluding fixture construction. Synthetic
in-memory providers have no operational authority. A full Platform Checkpoint
runs concurrently, so the following are bounded observations rather than an
isolated benchmark or production SLO. p95 uses nearest rank with n=10.

| Comparison | Samples | Median ms | p95 ms |
| --- | --- | --- | --- |
| read 0.1 | 10 | 72.83 | 110.93 |
| read 0.2 | 10 | 72.36 | 74.49 |
| write CREATE | 10 | 18.72 | 19.85 |
| write CREATE_DRAFT | 10 | 18.79 | 19.72 |
| write UPDATE | 10 | 18.54 | 20.00 |

All fifty measured comparisons match. No Rust-only speedup, throughput or
protected business-operation latency claim follows from these numbers. CI test
suite elapsed times are retained separately from operation latency.

## R14 exit and remaining scope

**R14 exit gate PASS:** the qualified evidence supports entry to R15-S01 as a
separate requested Slice. Default Primary is still Python, production cutover
and Python retirement are disabled, and no operational multi-process Golden
Journey or production latency acceptance is claimed. R15-S01 has not started.

Traceability: NSL-RUST-CUT-001, CUT-008 and DIFF-010 have R14 shadow acceptance
evidence; ART-001..007, WRITE-001..012, IDEM-001..008 and COMMIT-001..004 retain
their linked prior Slice verifications. The frozen global SRS baseline is not
rewritten by this report.
