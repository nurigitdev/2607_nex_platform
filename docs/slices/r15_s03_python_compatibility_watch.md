# R15-S03 — Python Shadow / Compatibility Watch

Status: **DEVELOPMENT/ISOLATED IMPLEMENTATION IN QUALIFICATION; OPERATING ACCEPTANCE DEFERRED.**
R15-S02 remains **INCOMPLETE**. The user explicitly approved advancing this
Slice's development/isolated work before production inputs exist. This is not
production Rust Primary admission, an operational observation window, or a
production mismatch-rate claim. No later Slice is started.

## Baseline and structural review

- Oracle: `28a949ec96581cbdc52c8133527b23bb5b72ee0a`.
- Core: `8352c9eefd89d28ca242198fc2d14316a342b5fd`.
- Parity lock SHA-256: `0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074`.
- Original dev/test producer: `8e4906e2b0e485a1ee90e65b42a4bcfd3ed6caab`; original admission SHA-256: `7db6ffe8fdb833df5035c09d46bbf178d92dcdaad141407be6eb1f05b52c2896`.
- Original admitted Python wheel: `d53658e`, SHA-256 `a89ce5fde1a32749565ba0906a2f1faf1d440ff6db2dfc07c0b2a581378507cb`.
- R15-S02 rehearsal-only admission SHA-256: `362e9760432af637dfeb97eba8becedbc7a260e40c543b03326c59c6ce06721b`, preserved; it is not a new Replay feed or a production grant.

The existing R15-S01 compiler transport has no provider/storage dispatch. Its
PythonReplayObserver accepts only recorded READ/WRITE evidence, and its Worker
isolates observer errors after durable Primary persistence and handoff. The
existing NativeReplaySnapshots adapter checks current authority, tenant,
retention and ciphertext integrity before revealing recorded values. These
interfaces provide the Slice's seams without changing the original 660-source
admission or R15-S02's 701-source admission inventory.

New code is owned by `services/nsl-watch`, outside both older inventories. It
depends on the existing host interfaces and NSL models; Core/Runtime do not
depend on Watch. There is no new database schema, SQL reader, Snapshot writer,
provider delegate, resume/claim/reservation path, rollout route or fallback.
New nested LF rules apply only to new Watch files; all historical source,
workflow and lock bytes/checks retain their existing rules.

## Observational contract

The host selects a `test` or `local_mock` Watch, explicit limits and an exact
expected-case map. Empty or incomplete observations cannot become a pass.
Immutable canonical records contain fingerprints, controlled case identifiers,
counts and safe codeless paths; inputs, outputs and credential material are
never retained in a Watch report. JSON is bounded by bytes/depth/nodes/records;
noninteger numbers, malformed hashes and invalid case kinds are refused.

Exact duplicates do not increase the denominator. Conflicting or invalid record
additions preserve previous evidence and latch an error; a later valid addition
cannot silently clear it. Missing cases, comparison mismatches and observer
errors are separate. Mismatch percentage uses only comparable observations and
is absent when the denominator is zero; an errored report never becomes a
successful zero-mismatch acceptance. Decimal formatting uses its own fixed
28-digit HALF_EVEN context. Sorting makes evidence independent of arrival order.

CompileWatch compares the original native compiler with the exact admitted
Python artifact. Success compares NSO bytes, semantic hash and source-bundle
hash. Failure compares code, phase and the source location exposed by both
legacy APIs. Python's legacy Diagnostic has a location, not an end SourceSpan;
this Watch does not invent one. Existing full compiler differential gates
continue to verify complete spans and diagnostic/public wire behavior.

ReplayWatchObserver is injected through the existing explicit Worker observer
seam. It pins the host's original submitted Job hash, admission/profile and
complete binding; rechecks current Replay authority; and loads the exact saved
Primary under the existing authenticated store. It validates phase, business
operation, input hash, principal and Skill identity before Replay, then checks
current authority and unchanged persisted Primary again before returning. It
returns the existing observer report shape. Failure remains observational:
the existing Worker preserves Primary state/results and never performs a
fallback or automatic WRITE retry.

The standalone qualifier verifies the retained wheel and all 65 installed NSL
source files/module origins, original producer manifests/binaries and all 701
preserved R15-S02 source files. Ten scenarios cover NSL 0.1/0.2 compile and READ,
Controlled WRITE prefix and recorded outcome Replay, compile failure and the
fixed Oracle corpus. The Oracle collector runs twice in isolated processes and
requires identical complete reports. Its four synthetic protocol archives are
bound to the original producer's Git blob hashes. Their Snapshot adapter uses
the recorded synthetic clock/data; it is not current production OA/TTL evidence.
Live integrations retain NativeReplaySnapshots' current-authority/TTL checks.

## Verification and traceability

| Verification ID | Requirement | Evidence |
| --- | --- | --- |
| R15S03-WATCH-01 | NSL-RUST-CUT-002/008, dev/test only | Bounded expected-case Watch, missing/error/mismatch distinction, deterministic bytes, unique denominators and conflict latch. |
| R15S03-REPLAY-01 | NSL-RUST-REPLAY-001/002/003/006, SEC-010 | Actual frozen Python observer on original READ/WRITE captures; admission/Job/binding/current-authority refusal; no live provider port. |
| R15S03-PRIMARY-01 | NSL-RUST-CUT-002, PERF-007 | Actual Queue/Worker native prefix persists WAITING and completes its job despite injected Watch error; one encrypted Primary record, no WRITE call or retry. |
| R15S03-COMPILE-01 | NSL-RUST-DIFF/HASH, CUT-008 | Original admitted release compiler success bytes/hash and failure code/phase/location comparison. Full frozen gates remain authoritative. |
| R15S03-ORACLE-01 | NSL-RUST-BASE/DIFF, CUT-006/007 | Fixed Oracle28a949e, exact historical wheel, two identical offline runs and preserved source/admission identities. |

QUALIFICATION_RESULTS_PENDING

## Remaining operating acceptance

Both R15-S02 production acceptance and R15-S03 operating Watch acceptance remain
incomplete. Actual production tenant/configuration, separate production
composition/admission and bounded operating observation must be supplied before
making production claims. This Slice's development artifact always reports
`production_acceptance: DEFERRED` and `r15_s02: INCOMPLETE`. Existing production
policy and ordinary Python routing remain unchanged.
