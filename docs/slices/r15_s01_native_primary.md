# R15-S01 — development/test Rust Primary

Status: **IMPLEMENTATION COMPLETE; FINAL QUALIFICATION IN PROGRESS.** This is
the R15-S01 development/test composition. R15-S02 production admission is outside
this Slice. Completion requires the linked local and original-artifact CI
evidence, not just a passing frozen Core run.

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
| NSL-RUST-CUT-002 | QUALIFICATION_PENDING, R15-S01 dev/test scope | Native planner → Queue → Worker; READ 0.1/0.2 and protected WRITE; Python observational comparison |
| NSL-RUST-CUT-008 | QUALIFICATION_PENDING | Frozen-Oracle full synthetic NSO/Result/intent/Audit/Replay comparison; protected success comparisons MATCH |
| NSL-RUST-INT-001/002 | IMPLEMENTED by frozen Core; integration qualification pending | Exact Job snapshot, RuntimeResult envelope and progress identity/order tests |
| NSL-RUST-HASH-006, AUD-002, DIFF-009 | QUALIFICATION_PENDING | Original Oracle blobs verified before compile/READ/WRITE/Audit comparison; original corpus unchanged |
| NSL-RUST-REPLAY-001/002/003/006, SEC-010 | QUALIFICATION_PENDING | Actual encrypted evidence, current principal, no live WRITE delegate, call-count zero |
| NSL-RUST-SEC-004, RUN-018 | QUALIFICATION_PENDING | Credential screening of public wire and broker; authenticated storage; safe codeless paths |
| NSL-RUST-PERF-007 | QUALIFICATION_PENDING | ACK loss and partial delivery rollback; persistent delivery/phase fences; provider count remains one |

Frozen Core statement/branch metrics are reported separately from the newly
scoped Platform host. New host coverage uses the qualified per-executable LLVM
collector with no source exclusions and the existing Platform 95%/94% thresholds.
The Python integration enforces the same thresholds for every new module. Final
evidence must identify original producer source, both original artifact ZIP
digests, target binary digests, startup admission and Linux/Windows conclusions.
