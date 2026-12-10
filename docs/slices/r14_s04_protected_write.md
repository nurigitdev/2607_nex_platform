# R14-S04 — protected Rust WRITE integration

Status: **COMPLETE — protected test environment only.** Final risk Checkpoint,
Oracle comparisons, fresh coverage, source producer and original-artifact
admission pass. Linux and Windows CI both succeeded. Ordinary Python Primary
remains selected. R14-S05 has not started.

Machine-readable evidence: [r14_s04_verification.json](r14_s04_verification.json).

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

## Original artifact admission

| Identity | Value |
| --- | --- |
| Producer source | `746a610db053b123a419aa00559ef81a41f29982` |
| Producer tree | `c7115dc7ce2c7cc695ab151f684e465bf5e7b2b0` |
| Admission commit | `bd3d045d3d086ec320e2c97dbaa13fa830513a38` |
| Admission SHA-256 | `e08646ad397593f1ba29872e091b6f53432a51c768b239d34a540b3855833a0f` |

The additive entry is
`deployment/locks/nsl-rust-protected-write-v1-746a610db053b123a419aa00559ef81a41f29982.json`.
It binds both original artifact IDs, ZIP digests/sizes, manifest/binary/tar
hashes, source tree and all **267** owned source inputs. Original producer tar
and repack bytes match; an independent local transport reconstruction matches
both. Downloaded ZIP bytes match GitHub artifact digests. The original admitted
Linux executable independently passed all eleven protocol/PostgreSQL cases.

Existing S01 candidate, S02 READ and S03 WRITE Shadow admissions were revalidated
against their original bundles. Root NSL tracked files, Oracle lock, parity
lock, Core Cargo.lock and the existing corpus are unchanged.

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
| Producer Python suite | Linux 238 passed; Windows 228 passed, 10 protected skips |
| Actual PostgreSQL cases | 10 passed; explicit opt-in required |
| Required business flows | Voucher Draft, current Project creation, membership ADD/ADD_MANY/REMOVE, deactivate, suspend/resume |
| Faults | Consumed resume, same-operation duplicate/payload conflict, actual commit response loss, requested/outcome storage failure, verification mismatch/revoked authority, policy revision drift, trust tampering |
| Commit uncertainty | Actual draft remains present; UNKNOWN_COMMIT_STATE / RECONCILIATION_REQUIRED; automatic WRITE retries 0 |
| Native protocol units | 10 passed; bounded per-field input/response mutation; no live unit provider |
| Oracle comparison | Linux 9 committed synthetic vectors plus 9 fresh captures; Windows 9 fixed cases; exact NSO bytes/hash, full prefix/CHECK/resource and intent/envelope/request bindings; Python live WRITE calls 0 |
| Original release in producer CI | Linux 11 passed; Windows 1 passed, 10 protected skips |
| Downloaded original Linux release | 11 passed; actual PostgreSQL included |
| Admitted release CI | Linux 217 passed; Windows 207 passed, 10 protected skips |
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
five targets have100%. The final source inventory contains267 files after the
portable unit and exact Oracle collector follow-ups. Added publisher subscription/lifecycle/receipt failure
units cover the existing paths without changing their implementation.

Checkpoint passed before the final Rust unit portability and CI source-byte
fixes. Production Python and the six Rust production sources stayed unchanged.
Relevant follow-up checks passed:56 bundle/materializer tests, Oracle comparison,
fmt/clippy/native tests, fresh coverage and both original-artifact CI matrices.

Linux bundles retain the GNU target and pinned glibc2.31 build/smoke environment;
the maximum required glibc symbol version is2.30. Network-free startup/rejection
smoke and positive PostgreSQL provider execution are verified separately.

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

## Final CI and cleanup evidence

Local reports under `reports/r14-s04/` include `work-state.json`,
`oracle-comparison.json`, `core-coverage/report.json`,
`native-coverage-harness-final/report.json`, per-test schema cleanup receipts,
and the installation conflict proof. Reports/private database settings are
ignored and must not enter source or artifacts.

Fresh immutable NSL CI runs:
[Rust quality](https://github.com/nurigitdev/2608_nsl/actions/runs/48505228154),
[Python quality](https://github.com/nurigitdev/2608_nsl/actions/runs/48505234229).
The fresh Core Rust Linux and Windows jobs and the Python quality run all
completed successfully.

New Platform CI also completed successfully on both OS:

* [Protected WRITE producer](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48539035062)
* [Original-artifact admission](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48541751689)

Actual PostgreSQL acceptance runs locally and on Linux CI. Windows verifies
portable adapter/receipt/protocol boundaries and its original executable;
the ten explicit PostgreSQL skips are not counted as live acceptance.

Two superseded producer runs were rejected and their artifacts were never
admitted. Windows first exposed a nonblocking socket in the unit RPC fixture;
only that fixture changed. Then checkout CRLF prevented exact Oracle source
attestation. A separate collector now materializes all65 Python files from
the fixed Git blobs; original checkout, Oracle and corpus stay unchanged.
Raw-byte checks remain strict. No production error class was made mutable.

Each protected case checks expected business state and removes only its unique
schemas. Local main/rehearsal/helper containers and volumes, and producer and
admission CI resources were removed with absence receipts. Main local teardown
also removes early prototype data. Known temporary local credential files
were deleted; no unrelated resource or database immutability guard was changed.
Private settings are not committed or uploaded.

Requirement/verification mapping for this Slice:

| Requirement scope | Verification evidence | State |
| --- | --- | --- |
| NSL-RUST-CUT-001 / DIFF-010 | Current business integration + exact Oracle protocol comparison + original artifact admission | R14-S04 verified |
| NSL-RUST-WRITE-001..012 | Native sole-provider execution, receipts, verification and faults | R14-S04 verified |
| NSL-RUST-IDEM-001..008 / COMMIT-001..004 | Duplicate/conflict, one dispatch, uncertainty and zero retries | R14-S04 verified |
| Approval/checkpoint/trust/artifact requirements | Real OA/WC decisions, atomic claims, credential/trust/binding negatives | R14-S04 verified |

This Slice record does not change the frozen global requirements baseline or
enable production Rust Primary. A final documentation-only commit may follow
the exact source and admission commits cited above.
