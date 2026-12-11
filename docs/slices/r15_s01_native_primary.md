# R15-S01 — development/test Rust Primary

Status: **PASS — R15-S01 development/test scope complete.** Machine-readable
acceptance is [r15_s01_acceptance.json](r15_s01_acceptance.json). The separate
production-admission Slice R15-S02 has not been started.


## Execution and ownership

The explicit `compose_native_primary` entry point requires a verified
`AdmittedNativePrimary`, a separately pinned `NativePlanningAdmission`, and
matching tenant/subject, producer commit and host admission. The deployment
loader validates both target bundles, the externally pinned admission digest,
all owned source hashes and original binary hashes. Public Jobs cannot select
this profile. `local_mock` permits READ only; live protected WRITE requires the
isolated `test` environment. Ordinary routing remains Python.

The real capability snapshot, planner, validator and executable-plan repository
produce one native LOCAL_SKILL step. Binding schema
`nex.dev-test.native-skill-binding/1.0` is nested inside the existing version 1.2
plan contract. Explicit validator injection preserves the default planner's
rejection of native bindings. The actual capability-aware Queue assigns the
step to `NativePrimaryWorker`. It uses the frozen native compiler and Runtime,
not a Python result relabeled as native.

The bounded private host accepts NSL 0.1/0.2 compilation and signed NSP execution
and emits IR 1.0/1.1 NSO, public Job/Result 1.0, real Runtime results, correlated
Audit events and ordered ProgressEvents. Job snapshots precede progress; durable
Result acknowledgment precedes terminal progress. Native Result, progress,
snapshot, binding and comparison records use AE-owned AES-GCM authenticated
storage. A separately admitted additive test migration has its own ledger and
does not change ordinary migration head `2517_ae_product_preparation_resume`.

WAITING preserves the actual checkpoint and approval request. RESUME uses current
OA identity, proof, policy, reservation and durable WRITE evidence through the
existing native boundary. Actual OA/WC/EOS tests cover Voucher Draft and the
current Project Application/approval path. Direct Project CREATE remains the
retired negative case. Commit uncertainty remains RECONCILIATION_REQUIRED and
automatic WRITE retries remain zero.

## Python observational comparison

The historical Platform-approved `d53658e` wheel is hash-verified independently.
It compares native compilation, READ/prefix results, Audit hashes and cold WRITE
Replay using actual encrypted recorded evidence. The comparison accepts no live
READ/WRITE provider, reservation, claim, or fallback execution port. Only the
isolated requester receives explicit current OA `nsl:replay:read`; missing,
revoked and cross-tenant authority fail before snapshot disclosure. Mutating
current OA after suspension still triggers the frozen exact-security checkpoint
rule. It releases the claim and invokes no provider.

Comparison failure is stored separately and cannot replace the Primary Result.
A fully validated READ response is retained when observational snapshot IO
fails; no snapshot reference is invented. Structural/type/hash-invalid provider
responses are still rejected by the actual Core Tool Contract validators.

## Approved delivery recovery

After native Result persistence but before acknowledgment/publication, a known
result can leave the step BLOCKED. That delivery fault is separate from native
commit uncertainty. An explicit `DELIVER_STORED_RESULT` Queue job validates current
principal, admission, real lease/attempt, exact original result/hash, retention,
Job snapshot, plan/step lineage, progress and durable WRITE receipts. It atomically
adds only missing terminal progress/StepResult/Queue completion under a persistent
per-execution/phase delivery fence. Matching prior publication is reused; conflicts
are refused. Transaction/CAS failure rolls back all publication. Expired original
leases are closed without rerunning native execution.

The recovery object exposes no Runtime, RESUME, approval claim, reservation,
provider or Python fallback port. Native Result/Audit and COMMITTED/VERIFIED or
UNKNOWN_COMMIT_STATE facts remain unchanged. Protected tests retain exactly one
business WRITE; repeated delivery adds no provider invocation or duplicate result.

## Fixed references and authorized differences

- Oracle: `28a949ec96581cbdc52c8133527b23bb5b72ee0a`.
- Rust Core: `8352c9eefd89d28ca242198fc2d14316a342b5fd`.
- Parity lock SHA-256:
  `0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074`.
- Historical wheel SHA-256:
  `a89ce5fde1a32749565ba0906a2f1faf1d440ff6db2dfc07c0b2a581378507cb`.

The original Oracle, corpus, Core source and 50 preexisting deployment locks are
preserved. The new dev/test profile, native planning admission, explicit test
Replay authority and delivery-only recovery are the four user-approved additions
described in the adjacent decision records. Existing stricter Rust decisions
remain covered by the frozen parity lock. No unapproved semantic difference is
accepted.

## Traceability and verification

| Requirement | Slice status | Verification and evidence |
| --- | --- | --- |
| NSL-RUST-CUT-002 | IMPLEMENTED, R15-S01 dev/test scope | Native planner → Queue → Worker; READ 0.1/0.2 and protected WRITE; Python observational comparison |
| NSL-RUST-CUT-008 | VERIFIED, R15-S01 | Frozen-Oracle full synthetic NSO/Result/intent/Audit/Replay comparison; protected success comparisons MATCH |
| NSL-RUST-INT-001/002 | VERIFIED by frozen Core and R15-S01 integration | Exact Job snapshot, RuntimeResult envelope and progress identity/order tests |
| NSL-RUST-HASH-006, AUD-002, DIFF-009 | VERIFIED, R15-S01 | Original Oracle blobs verified before compile/READ/WRITE/Audit comparison; original corpus unchanged |
| NSL-RUST-REPLAY-001/002/003/006, SEC-010 | VERIFIED, R15-S01 | Actual encrypted evidence, current principal, no live WRITE delegate, call-count zero |
| NSL-RUST-SEC-004, RUN-018 | VERIFIED, R15-S01 | Credential screening of public wire and broker; authenticated storage; safe codeless paths |
| NSL-RUST-PERF-007 | VERIFIED, R15-S01 | ACK loss and partial delivery rollback; persistent delivery/phase fences; provider count remains one |

Frozen Core statement/branch metrics are reported separately from the newly
scoped Platform host. New host coverage uses the qualified per-executable LLVM
collector with no source exclusions and the existing Platform 95%/94% thresholds.
The Python integration enforces the same thresholds for every new module. Final
evidence must identify original producer source, both original artifact ZIP
digests, target binary digests, startup admission and Linux/Windows conclusions.


## Final verification

Producer source `8e4906e2b0e485a1ee90e65b42a4bcfd3ed6caab` and its original
Linux/Windows ZIPs are immutable. Admission metadata commit
`99b90f0e414f9a12e7d1d82848f5e7d848bc9751` pins entry SHA-256
`7db6ffe8fdb833df5035c09d46bbf178d92dcdaad141407be6eb1f05b52c2896`.
The producer qualification JSON is a pre-admission historical snapshot; the
acceptance JSON above records the completed admission gate. Documentation-only
follow-ups preserve all 660 producer-owned source bytes and this admission pin.

- [Original producer CI](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48710315238): Linux and Windows SUCCESS.
- [Original-artifact startup admission CI](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48713892324): Linux 367 PASS; Windows 334 PASS and 33 explicitly unconfigured protected-PostgreSQL cases skipped. Windows skips are not live database acceptance.
- [Frozen Core Rust CI](https://github.com/nurigitdev/2608_nsl/actions/runs/48694569313) and [Python CI](https://github.com/nurigitdev/2608_nsl/actions/runs/48694572827): SUCCESS.
- NSL local Python quality, exactly once: 2,391 PASS; statement 99.28%, branch 98.11%.
- Platform full checkpoint: 23,812 PASS, 235 protected/environment skips; statement 98.20%, branch 96.58%; contract and architecture audits PASS.
- Frozen Core Rust: 22,532/22,759 executable lines (statement proxy), 3,084/3,146 branches: **99.00% / 98.03%**.
- Separate new Platform Rust host: 2,429/2,555 executable lines, 233/246 branches: **95.07% / 94.72%**, LLVM warnings0, no exclusions.
- Admitted Python integration, all 13 new modules: Linux **99.33% / 98.45%**; Windows **98.82% / 97.09%**, with each file meeting 95%/94%.
- Original admitted release on local Ubuntu20.04.6/glibc2.31: protected PostgreSQL/OA/WC/EOS and delivery recovery **33 PASS**. Retried delivery calls no provider; successful completed-write recovery preserves the original single business WRITE.
- Original 315 producer sources, 50 deployment locks, Oracle and parity pins: unchanged. Owned local and CI PostgreSQL containers/volumes: removed.

Normal terminal handoff enters AE's existing RESULT_VERIFY phase atomically with
its StepResult. Recovery preserves an already recorded completion time or uses
the persisted StepResult completion time, without changing the native Result.
A concurrent incompatible Agent phase rolls back publication.
