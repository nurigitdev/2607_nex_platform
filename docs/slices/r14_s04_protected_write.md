# R14-S04 — protected Rust WRITE integration

Status: **LOCAL GATES PASS; ARTIFACT/CI ADMISSION PENDING.** The user approved
the test-only installation boundary. Final risk Checkpoint, fresh host coverage
and Oracle comparisons pass. Source producer and immutable artifact admission
are the remaining completion steps. R14-S05 has not started.

## Preserved baselines

* Python Oracle: `28a949ec96581cbdc52c8133527b23bb5b72ee0a`.
* Native Core dependencies: `8352c9eefd89d28ca242198fc2d14316a342b5fd`.
* Parity lock SHA-256:
  `0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074`.
* Platform baseline: `69878dfc1dda81d6cced429f4076ea36db83299f`.
* Historical Primary wheel SHA-256:
  `a89ce5fde1a32749565ba0906a2f1faf1d440ff6db2dfc07c0b2a581378507cb`.
* All **45** Platform lock files present at that baseline are byte-identical.
  Existing READ/WRITE Shadow hosts and ordinary backend selection are unchanged.

## Approved and implemented boundaries

The additive `nsl-protected-write-host` uses Rust 1.99.1 / Edition 2024 and the
same 55 reviewed registry records. All NSL dependencies pin the frozen Core.
It uses native prefix/suspension/resume/approved-execution orchestration and
Platform-owned real OA/WC policy, approval, idempotency, requested-evidence,
provider and outcome-receipt ports. Python does not orchestrate a parallel
business WRITE. The private broker has bounded canonical messages, independent
artifact/key/catalog admission, current principal checks, session/input binding,
sequence replay rejection and a registered method inventory. Explicit provider
cancellation awaits its final return or cleanup error without automatic retry.

The user approved a separate test-only host/admission and isolated PostgreSQL
roles/databases. Its manifests require `PROTECTED_WRITE_TEST_ONLY`, retain
ordinary Python Primary and prohibit production activation. No production
cutover or protected Golden Journey claim is made. HTTP providers use the real
owning service applications via ASGI transport, with real PostgreSQL business
transactions and actual OA/WC services; this is a protected integration test,
not a deployed multi-process production journey.

Current Project creation follows the user-approved Application CREATE/SUBMIT/
REQUEST_APPROVAL, actual TEAM_LEAD and CEO decisions, then EOS materialization.
The test asserts no Project exists before committee approval. Direct Project
CREATE remains the installed HTTP 410 / `EOS_PROJECT_DIRECT_CREATE_RETIRED`
negative. The legacy flag is never enabled.

The approved live clock contract preserves issuer timestamps/TTL. It samples
the Guard clock after collecting actual policy/precondition evidence. A
single-use snapshot re-queries current authorization revision and all policy
request/decision bindings at the policy port; changes, expiry and late replies
fail before provider dispatch. Native outcome metadata retains the explicit
Core evaluation timestamp; durable receipts retain actual persistence time.
Current scope is also required before approval preparation and verification
READ. Revocation after commit preserves COMMITTED and blocks that READ.

AE owns immutable checkpoint storage, atomic versioned claim/release/consume,
cold resume reconstruction and full requested/outcome identity/hash/receipt
binding. Both new error classes remain frozen. Class-based transaction/broker
contexts preserve those errors without weakening their immutability.

## Verified results so far

| Verification | Observed result |
| --- | --- |
| Focused host/state/security/bundle suite | 123 passed, 0 failed |
| Actual PostgreSQL cases | 10 passed; explicit opt-in required |
| Required business flows | Voucher Draft, current Project creation, membership ADD/ADD_MANY/REMOVE, deactivate, suspend/resume |
| Faults | Consumed resume, same-operation duplicate/payload conflict, actual commit response loss, requested/outcome storage failure, verification mismatch/revoked authority, policy revision drift, trust tampering |
| Commit uncertainty | Actual draft remains present; UNKNOWN_COMMIT_STATE / RECONCILIATION_REQUIRED; automatic WRITE retries 0 |
| Native protocol units | 10 passed; bounded per-field input/response mutation; no live unit provider |
| Oracle comparison | 9 committed synthetic vectors plus 9 fresh captures; exact NSO bytes/hash, full prefix/CHECK/resource and intent/envelope/request bindings; Python live WRITE calls 0 |
| NSL local Python quality | Exactly one invocation; 2,391 passed; statement 99.28%, branch 98.11% |
| Frozen Core qualified Rust coverage | 22,532/22,759 = 99.00%; branch 3,084/3,146 = 98.03%; LLVM warnings 0 |
| Separate new-host Rust coverage | 1,422/1,495 = 95.12%; branch 111/118 = 94.07%; all six `src/*.rs`, no exclusions; LLVM warnings 0 |
| Fresh PostgreSQL provisioning recipe | Fresh service roles/databases, migrations and real native Voucher execution passed; its owned container/volume removed |
| Platform Checkpoint | **PASS:** 23,516 passed, 0 failed, 192 skipped; all6commands passed in1,291.958seconds |
| Platform coverage | statement98.31%, branch96.83%; all6explicit targets individually pass95%/94% |

Rust statement figures use the existing qualified executable-line proxy.
The new host report is a separate Platform scope, never combined with or used
to inflate the frozen Core report. Collection retains the frozen R13 per-build
identity aggregation. The finite expanded mutation matrix has an explicit
600-second test-process bound; an earlier 180-second partial run was rejected
and its profiles were not reused.

Directory-based Python coverage collection follows the existing Platform gate.
Module-name selection reproduced an existing SQLAlchemy cache traversal error
on the old 46 publisher tests; the unchanged directory selection passed those
46 and the focused integration collection. No dependency or threshold was
changed. The settled installation boundary passed the final Checkpoint with all265
owned qualification input hashes fixed. All six changed Python targets have
100% statement coverage; host transport branch coverage is96.43% and the other
five targets have100%. Added publisher subscription/lifecycle/receipt failure
units cover the existing paths without changing their implementation.

## Approved installation-boundary correction

`product_coordinator_activation._migration_inventory` hashes every ordinary
`database/nex-ae-api/migrations/*.sql` file. Existing MyBee activation/rollback
locks pin that inventory through `2517_ae_product_preparation_resume`.
The prototype's new `2518_ae_native_controlled_state.sql` changes its head,
inventory hash, rollback binding and content hashes. Seven activation/closure
tests correctly reject that change. This is unrelated to Oracle semantics or
Rust provider success.

Read-only reconstruction from the baseline migration blobs reproduces both
committed locks **exactly**; every old migration and all 45 lock files remain
unchanged. Local evidence: `reports/r14-s04/migration-activation-conflict.json`.

The user approved the recommendation to continue. The new SQL now lives under
`database/nex-ae-api/protected-nsl-test-migrations/`, outside the ordinary
migration inventory. AE owns `nsl_native_test_schema.install_native_test_schema`,
called explicitly by the protected bootstrap. It requires the test mode and
reviewed SQL SHA-256, the exact `nex_ae_test` database / `nex_ae_user` role, a
uniquely owned `r14_s04_<32 hex>` schema and ordinary head2517. A separate
`ae_native_nsl_test_schema` ledger atomically records the SQL hash; inconsistent
reinstallation or missing owned tables is rejected. The ordinary migration
runner, inventory, activation/rollback documents and all45 old locks are
unchanged. The earlier seven failures are retained as historical evidence.

Installer boundary units:23PASS. Old activation plus actual protected flows:
27PASS. A new empty PostgreSQL instance also passed all10 protected cases using
the private installer, then its owned container and volume were removed. The
portable no-PostgreSQL test selection passed207 with10 explicit protected skips;
every changed production Python target met95% statement /94% branch. These
skips are unit scope, not protected acceptance evidence.

## Evidence and remaining work

Local reports under `reports/r14-s04/` include `work-state.json`,
`oracle-comparison.json`, `core-coverage/report.json`,
`native-coverage-final-inputs/report.json`, per-test schema cleanup receipts,
and the installation conflict proof. Reports/private database settings are
ignored and must not enter source or artifacts.

Fresh immutable NSL CI runs:
[Rust quality](https://github.com/nurigitdev/2608_nsl/actions/runs/48505228154),
[Python quality](https://github.com/nurigitdev/2608_nsl/actions/runs/48505234229).
The fresh Core Rust Linux and Windows jobs and the Python quality run all
completed successfully. New Platform producer/admission CI is still pending
the source quality gate and installation decision.

Next: qualify actual immutable Linux/Windows
bundles plus additive admission. Then verify the original admitted release
binaries and actual PostgreSQL cases, record remote HEAD/CI evidence, and remove
only this Slice's remaining owned ephemeral PostgreSQL resources. No R14-S04
source commit or push is authorized by a failed mandatory gate.

Requirement/verification mapping for this partial Slice:

| Requirement scope | Verification evidence | State |
| --- | --- | --- |
| NSL-RUST-CUT-001 / DIFF-010 | Current business integration + exact Oracle protocol comparison | Local evidence; final admission pending |
| NSL-RUST-WRITE-001..012 | Native sole-provider execution, receipts, verification and faults | Focused PASS; full gate pending |
| NSL-RUST-IDEM-001..008 / COMMIT-001..004 | Duplicate/conflict, one dispatch, uncertainty and zero retries | Focused PASS; full gate pending |
| Approval/checkpoint/trust/artifact requirements | Real OA/WC decisions, atomic claims, credential/trust/binding negatives | Focused PASS; install/admission pending |

No global requirement status is advanced by this partial record.
