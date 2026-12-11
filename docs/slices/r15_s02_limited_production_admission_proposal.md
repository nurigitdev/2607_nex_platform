# R15-S02 — limited production admission decision

Status: **R15-S02 INCOMPLETE — READ-ONLY HOST/ADMISSION ISOLATED VERIFICATION COMPLETE; PRODUCTION TENANT/CONFIGURATION UNCONFIRMED.**
The Slice request authorizes preparation of limited production admission. The
rollout unit, production execution/storage boundary and rollback ownership rules
below are not specified by the Slice plan or an existing NSL production
admission. The user approved the separate production boundary and future-only rollback contract. The user has approved READ only, a 30-minute admission window, at most 10 new jobs and one concurrent assignment. Repository discovery has verified the candidate D12 signed release; the actual production tenant and protected operating configuration remain unconfirmed.

The NSL local quality invocation for R15-S02 has been consumed exactly once: 2,391 tests passed, statement 99.28%, branch 98.11%. Fresh Rust Core coverage passed at 99.00% / 98.03% (22,532/22,759 lines; 3,084/3,146 branches). These Core results do not admit a production host. This document records preparation, not production contact approval or a completed Slice.

## Fixed baseline

| Item | Preserved identity |
| --- | --- |
| Platform baseline | `7d78a7b6aa2ef041bf8337bfd6028d57c8a7ef18` |
| Python Behavioral Oracle | `28a949ec96581cbdc52c8133527b23bb5b72ee0a` |
| Oracle lock SHA-256 | `0fa65de90dd3fb1742e51754615cd14bfab371128e92338d985191648d1d37ce` |
| Rust Core | `8352c9eefd89d28ca242198fc2d14316a342b5fd` |
| Rust parity lock SHA-256 | `0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074` |
| R15-S01 producer | `8e4906e2b0e485a1ee90e65b42a4bcfd3ed6caab` |
| R15-S01 admission SHA-256 | `7db6ffe8fdb833df5035c09d46bbf178d92dcdaad141407be6eb1f05b52c2896` |
| Retained approved Python wheel | `d53658ec2ab0b42e995fe0ebe80badd53218feec`; SHA-256 `a89ce5fde1a32749565ba0906a2f1faf1d440ff6db2dfc07c0b2a581378507cb` |

The plan requires a bounded tenant/Skill/operation rollout when architecture
permits, otherwise an explicit cutover window and rollback criteria. It also
requires retention of the Python artifact for controlled rollback/reference.
The later full production cutover and Python retirement remain R15-S04/S05.

## Structural findings

1. `deployment/environments/production.yaml` explicitly sets
   `production_contact_allowed: false` and `admitted_background_profiles: []`.
   It requires immutable artifacts, external secret references, no loopback and
   no local storage. This repository policy is not evidence of a live production
   deployment or permission to change an unidentified deployment.
2. `services/_shared/nex_nsl_primary_admission.py` and
   `services/nex-ae-api/nex_ae_api/nsl_native_primary_composition.py` accept only
   `local_mock`/`test`. Existing R15-S01 manifests explicitly declare
   `production_primary: false`. Reusing that admission as production would
   violate its scope.
3. `nsl_native_primary_schema.py` admits only database `nex_ae_test`, role
   `nex_ae_user`, and an owned `r15_s01_<32 hex>` schema. It cannot be used as a
   production migration or as an operating-data retention contract.
4. The ordinary `nsl_backend_profiles.py` registry allows Python profiles and
   requires the Python v0.2 in-process profile for WRITE. Native planning is an
   explicit opt-in with a dev/test admission, not a production route.
5. R15-S01 owns 660 source files. Its source inventory includes all AE Python
   modules through filesystem globs. Adding modules can change that inventory
   even without editing old file bytes. A production implementation needs its
   own source/admission context; the old consumer must not be represented as
   admitting an updated checkout. Preserve the original producer/source context,
   old bundles, old entry bytes and old verification behavior.
6. The tracked product capability registry includes active Python registrations,
   but no Rust limited-production cohort was found. Repository issue search for
   R15-S02 returned no issue supplying the missing operating decision. Registry
   `ACTIVE` does not select an authorized production tenant or deployment.

## Recommended production boundary

Create a separately versioned limited-production host/profile/admission and
production composition, using frozen Core8352c9e. Keep the old dev/test admission
and original source context available. Do not remove the old environment
guards or relabel a dev/test bundle as production.

Add an AE-owned durable rollout/assignment ledger and a reviewed, versioned,
additive production migration. Do not execute the disposable test installer
against production or delete retained checkpoint/result/evidence data on rollback.
Use external protected configuration references for existing OA, EOS, WC and
AE persistence; retain credentials outside Source, Job, Result, progress and
repository evidence.

The production descriptor must bind the rollout ID/revision, tenant, exact Skill
ID/version/semantic hash/package hash, exact Tool Contract hashes and allowed
operations, admission/producer/binary identity, activation/expiry window,
operator authority and admission/concurrency budgets. No wildcard tenant or
implicit version range is allowed. Public Jobs cannot enable the profile.

The default rollout state is disabled. A selected request with invalid admission,
identity, current authority, expiry or exhausted limits is rejected before
execution. An execution failure cannot silently select Python or retry WRITE.

### First cohort bounds approved — actual production context pending

The user approved the recommended READ-only scope and limits. The D12 Skill/package below is verified from repository release sources; actual production tenant/configuration binding and production admission remain outstanding:

| Field | Candidate / unresolved input |
| --- | --- |
| Capability | `PROJECT.WORK_CODE_SET.GET` |
| Skill | `MYBEE.D12.PROJECT_WORK_CODE_CONTEXT` |
| Exact version | `1.0.0` |
| Semantic hash in registry | `sha256:a3f4e3d97e646f5e7c8f7957cb1981fbabdc019b379c565c9d7759bfcd8fd13e` |
| Registry | `deployment/environments/ae-product-capability-registry.mybee-m1.v4.json` |
| Registry semantic hash | `sha256:756fc04ab2d33302c4e533c27ef4de171c3551323e91441e06a0cd50ddcb0f69` |
| Package | `domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12.v3.nsp`; package hash `sha256:a2397cc11559d882e11bfaaa4ecf742ab965158b1cbcebb8dc32bf0eaf477b9c`; repository Ed25519/source verification passed |
| READ Tool Contract | `PROJECT.WORK_CODE_SET.GET@1.0.0`; `sha256:50990f91b45cecaca6897f57aa2b936e62519dfb19a8c4de8b164420d0c93cb5`; scope `project:work-code:read` |
| Production tenant | **REQUIRED — not selected** |
| Production configuration path | **REQUIRED — protected reference path, not secret values** |
| Window and limits | **User approved:** READ only; maximum 30 minutes from actual activation, 10 new jobs, one concurrent assignment. Activation has not started. |
| WRITE operations | Empty for the recommended initial cohort |

Do not infer underlying tool identities solely from the capability name. Resolve
the signed artifact/catalog and pin their actual hashes before admitting it.
An operator may choose a different bounded cohort explicitly. A cohort containing
WRITE needs its exact operations and current business authorization, rather
than inheriting permissions from the R15-S01 synthetic tests.

## Recommended ownership and rollback contract

1. Atomically persist backend ownership and rollout revision before an execution
   is queued, before approval/reservation/provider mutation. Bind the business
   operation identity, request identity and exact admitted artifact. Conflicting
   reassignment or reuse with different inputs must be rejected.
2. Rollback/kill switch closes new Rust admission. It changes routing only for
   future unassigned work. Unselected work retains the existing Python route.
   Requests already assigned to Rust remain tied to the recorded owner and
   artifact; no implicit Python takeover is permitted.
3. Keep in-flight work, WAITING checkpoints, approval claims, reservations,
   durable WRITE evidence and delivery-only recovery under the recorded owner.
   Disabling a rollout must not turn a pending Rust WRITE into a Python WRITE.
   Preserve current-authority and proof/TTL checks on every continuation.
4. UNKNOWN_COMMIT_STATE remains RECONCILIATION_REQUIRED. Automatic WRITE retries
   are zero. Stored Result delivery recovery does not execute Runtime/RESUME or
   call a provider. Rollback never infers commit or compensates a business WRITE.
5. Retain the exact approved Python artifact for future eligible routing and
   offline/reference comparison. Python Shadow accepts only safe READ/compile
   comparison or recorded evidence Replay; live duplicate WRITE remains zero.
6. State transitions and kill-switch authority are durable, revision/CAS guarded
   and auditable across restarts and concurrent workers. Rollback does not drop
   the operating ledger or rewrite historical Results/evidence.

These ownership semantics matter even with a READ-only initial cohort: they
must not accidentally authorize WRITE when a rollout is expanded later.

## Verification after the decision

Affected requirements: NSL-RUST-CUT-002/006/007/008 and the existing integration,
authorization, replay and crash/no-duplicate-WRITE requirements. Status remains
**INCOMPLETE / COHORT AND PRODUCTION ADMISSION PENDING** for R15-S02; frozen traceability fingerprints and
the R15-S01 acceptance record are not changed.

- Verify exact cohort membership, no wildcard/version drift, expiry and budgets
  with 0/1/MAX-1/MAX/MAX+1 boundaries; current-principal/tenant isolation.
- Verify durable owner CAS, mixed-runtime races, restart, rollback during WAITING
  and uncertain commit, duplicate resume/delivery, and provider calls/retries.
- Verify disabled/out-of-cohort routing and refusal of selected-but-invalid
  admissions before execution; prove no silent fallback or live duplicate WRITE.
- Verify production migration admission, retention and rollback without deleting
  evidence; keep dev/test and production admission/source contexts distinct.
- Verify Python reference-wheel bytes and controlled rollback availability.
- Run fixed-Oracle differential and security gates, existing NSL/Platform quality,
  separately scoped Rust statement/branch coverage to two decimals, and Linux/
  Windows producer and admission CI against original artifacts.
- Distinguish isolated production-contract rehearsal from actual limited
  production activation. Test databases and synthetic tenants cannot be used as
  proof of production acceptance. Missing approved production inputs leave this
  Slice incomplete, rather than producing a fabricated production PASS.

## Required decision and operating inputs

The separate production boundary and durable ownership/future-only rollback contract are approved. The READ-only window/job/concurrency limits are approved, and the repository signed Skill/package has been verified. The remaining required inputs are the actual production tenant and the protected production configuration file path or external-reference resolver. The production host/artifact admission and live acceptance remain outstanding. No credential values should be sent through chat or committed.

Scope-independent preparation now includes `services/nsl-production/nex_nsl_production`, the additive candidate migration `database/nex-ae-api/limited-primary-migrations/0001_rollout.sql`, ownership/rollback tests, and a preparation-only Linux/Windows workflow. The package is outside the original 660-file admission inventory. The production environment policy and all 56 existing lock files remain byte-identical. The candidate migration has only been executed in owned disposable test namespaces.

No production host/bundle/profile has been admitted, no ordinary planner/Queue/Worker route has been changed, and no production migration or activation has been performed. Runtime, approval, reservation and provider ports are deliberately absent from this control-plane component. Their production composition and exact artifact admission remain outstanding. Actual production contact/activation and a completed production-acceptance claim require the approved cohort and protected operating inputs.


## Prepared control-plane behavior

- Strict immutable descriptor: exact tenant/Skill/version/semantic/package/contract hashes, admitted producer and retained Python wheel, time window and bounded job/concurrency limits. Publication is disabled by default; operator authority and revision/CAS are required to activate or roll back.
- PostgreSQL row locks serialize rollout decisions. Backend ownership is persisted once per tenant/business operation, with a unique execution identity. Exact retries return the stored owner; changed payload/principal/execution/artifact cannot take over that owner.
- Selected work with invalid authority/artifact/window/budget is rejected without a Python fallback. Out-of-cohort or future work after rollback receives its own durable Python assignment. Existing Rust ASSIGNED/RUNNING/WAITING/terminal/RECONCILIATION_REQUIRED owners are preserved after restart and rollback.
- RECONCILIATION_REQUIRED has no automatic execution transition. Current authority and admitted artifact verification still apply to continuations. The ledger cannot itself execute or retry WRITE; production lease/phase fences and validated Result/evidence delivery still need composition before admission.
- AES-GCM protects descriptor, owner, state and event bodies with realm-specific associated data. Mutable row metadata is checked against authenticated state and the latest event; operator audit verifies the full chained event history. This assumes the durable database and external key remain trusted; it is not a claim of preventing restoration of a complete older database snapshot.
- New tests use synthetic identity/artifact verifier dependencies. They prove the control-plane contract, not live production authority or a signed production package. The separate PostgreSQL rehearsal uses loopback only, owned disposable schemas, and cleans up its container and secret file.

### Current preparation evidence

- Affected existing regression: 65 passed.
- Model/ledger and protected PostgreSQL cases: 105 passed; original-source/lock preservation: 2 passed.
- Prepared Python component statement: 99.05% (312/315); branch: 97.46% (115/118), above the Platform component 95%/94% policy. These are Python control-plane metrics, separately scoped from Rust Core.
- PostgreSQL races cover same-request duplication, competing execution identity, concurrent admission budget, WAITING restart/rollback, atomic failure and competing rollout ownership. No test calls a live business provider.
- Preparation producer `0ecbcce4f463b2bc07d9f718e340d1cca3b6a204` is pushed and remote HEAD verified. In run `48721903974`, Linux passed; Windows reported 100 passed, 6 PostgreSQL-only skips and 1 preservation failure caused by CRLF checkout of the existing lock README. A 56-file isolated checkout experiment reproduced 27 mismatches and reduced them to zero with a proposed LF attribute rule. The user approved the exact LF checkout rules for the existing lock README, root JSON files and Python production lock. The rules are now applied without changing any original lock blob or byte comparison; Linux/Windows CI must pass on the corrective commit. The final Platform checkpoint passed: 23,962 passed, 241 conditional skips, statement 98.29%, branch 96.79%; all five checkpoint commands passed. Actual production acceptance remains pending.


## Final preparation verification (production acceptance incomplete)

Qualified control-plane source: `41975f2fe8fcafd73ea48be799cc24a9fc30c6c1`.
This source commit contains the approved checkout fix; the original failed
run is retained as diagnostic history. A later documentation-only commit
does not replace this qualified producer identity.

| Verification ID | Requirement / scope | Result and evidence |
| --- | --- | --- |
| R15S02-OWNER-01 | NSL-RUST-CUT-002 preparation | Strict descriptor, durable owner, revision/state CAS, future-only rollback and restart tests pass; production Stage 2 remains incomplete. `tests/test_r15_s02_rollout.py`, `tests/test_r15_s02_postgres.py`. |
| R15S02-RETAIN-01 | NSL-RUST-CUT-006/007 retention evidence | All 660 original source files and 56 existing lock files preserved. Exact retained wheel rebuilt and its SHA-256 verified. `tests/test_r15_s02_preservation.py` and preparation CI. |
| R15S02-PARITY-01 | NSL-RUST-CUT-008 existing baseline | Frozen Oracle/parity/compiler/runtime/security gates pass. No production-cohort mismatch rate is claimed; no cohort has been activated. |
| R15S02-QUALITY-01 | Existing regression/coverage gates | NSL local invocation exactly once: 2,391 passed, 99.28% statement / 98.11% branch. Platform checkpoint: 23,962 passed / 241 conditional skips, 98.29% / 96.79%, 5/5 commands pass. |
| R15S02-CI-01 | Portable preparation | Linux: 107 passed. Windows: 101 passed, 6 PostgreSQL-only skips; the same six pass on Linux/local PostgreSQL. |

- Preparation + wheel CI: https://github.com/nurigitdev/2607_nex_platform/actions/runs/48722862147 — success, Linux/Windows, source `41975f2f`.
- Existing Python quality/wheel CI: https://github.com/nurigitdev/2608_nsl/actions/runs/48720873165 — success, Linux/Windows, source `3100ccf5`.
- Existing Rust/Oracle/security CI: https://github.com/nurigitdev/2608_nsl/actions/runs/48720869985 — success, Linux/Windows, source `3100ccf5`. Fresh CI and local Core coverage both report 22,532/22,759 statement-line observations (99.00%), 3,084/3,146 branches (98.03%), LLVM warnings 0.
- Separately scoped prepared Python control plane: Linux 99.05% statement / 97.46% branch; Windows 98.10% / 94.92%, meeting its Platform 95%/94% policy. These values are not combined with Rust Core.
- Protected PostgreSQL test resources and secret file were removed; no production database migration, admission, host execution or business provider call occurred.

The remaining work is production cohort/configuration selection, its separate
production host/composition and exact artifact admission, followed by actual
bounded production verification. Repository preparation and synthetic tests
do not fulfill that acceptance gate. Oracle `28a949e`, parity lock and original
admissions remain fixed. Root traceability fingerprints are unchanged.


## Operating-input discovery continuation

Verification ID: **R15S02-INPUTS-01**. The user approved READ only, 30 minutes,
10 new jobs and concurrency 1, and requested discovery from existing Platform
settings/documents with a stop on an unconfirmed item. The admission window
has not started; no activation/expiry timestamp is fabricated.

The current remote Platform master was checked as
`c3b7df7bcaac8da634222fddd545e90a96ee9316`. The relevant production policy,
secret-reference manifest, release lock, capability registry and runbooks match
that source. The existing `load_m1_signed_skill_release()` was called directly
with the admitted Python environment. It verified Ed25519, package/source/NSO
identity, catalog, registry and activation bindings under its repository
production verification policy. This was offline repository admission checking,
not current deployed production authority/trust admission.

Confirmed inputs and their hashes are recorded in
`docs/slices/r15_s02_operating_input_discovery.json`. The package file SHA-256 is
`599b18f6f458cbf42e9d5ed973877b60dd6e8b8f966b53a34f47715c2d3a5b70`,
separate from its semantic package hash above. The package also contains
`MYBEE.D04.JOURNAL_POSTING`; that WRITE Skill is outside the approved scope and
must remain unavailable through the future READ-only host/admission.

**Stop: actual production tenant and protected configuration are unconfirmed.**
The named `VO00` tenant belongs to the historical Demo/development boundary.
The current canonical deployment runbook likewise admits eight development
databases. Neither identifies an approved production tenant for R15-S02.
The production configuration manifest names external secret-reference
variables but not their actual deployed resolver/configuration file. No local
`.env.local` or relevant injected NEX configuration names were present. No
endpoint was guessed and no unrelated service was contacted.

Supply the actual production tenant ID with its authoritative configuration or
OA reference, and the protected production configuration path/resolver (no
credential values). Development/test tenant substitution would be a separate
scope decision and cannot count as limited production acceptance. The earlier
qualified source/CI/coverage results remain historical baseline evidence; this
continuation changes documentation only and does not consume another NSL local
quality invocation. No runtime source, frozen lock, provider connection,
production migration, rollout activation or production admission was changed.


## READ-only isolated implementation continuation

The user explicitly requested completing the approved READ host/admission and
isolated verification while leaving **R15-S02 incomplete** until actual
production inputs are available. Earlier preparation-only statements above
are historical phase evidence. The new executable and READ adapter below add
an isolated execution boundary; they do not grant production contact.

The separate `native/nsl-limited-read-host` crate pins Rust 1.99.1, frozen Core
`8352c9e`, and the same 55 registry dependency versions/checksums. It selects only
the exact signed D12 Skill and READ Tool Contract recorded by INPUTS-01. The
mixed signed package is verified in full; its D04 WRITE Skill is rejected.
There is no WRITE, approval, reservation, claim or Python fallback port.

The new `read_admission.py`/`read_primary.py` adapter uses a separately pinned
**rehearsal-only** entry, checks every executing adapter's hash and module
origin, and requires a durable ASSIGNED→RUNNING owner transition before the
native Runtime can call READ. A current principal/scope check occurs before
execution, provider use, Result storage and delivery. The entire canonical Job
is bound to the persisted request. Result identity, value types,
classification and resource limits are validated before atomic encrypted
storage. After a lost acknowledgement, delivery uses the stored Result and
cannot execute Runtime or call a provider again. Additive migration
`0002_read_result.sql` was applied only to owned disposable test schemas.

The descriptor retains the approved READ-only 1,800-second window, ten new jobs
and one concurrent assignment. Test activation uses explicit synthetic
identities/time in isolated stores; no production activation window has begun.
Existing production policy, ordinary planner/Queue/Worker routes, original
admissions, 660 original source files and 56 existing lock files are preserved.

Verification IDs:

| Verification ID | Scope |
| --- | --- |
| R15S02-READ-HOST-01 | Exact signed D12 READ selection; WRITE denial; authenticated one-time owner start before provider invocation. |
| R15S02-READ-ORACLE-01 | Complete Result bytes against fixed Oracle28a949e for success and missing READ/Skill execution scope. |
| R15S02-READ-FAULT-01 | Malformed IO/metadata, changed bindings, expiry, budget/concurrency, PostgreSQL atomicity/restart and delivery after lost ACK; no reexecution. |
| R15S02-READ-ADMIT-01 | Original Linux/Windows CI artifact, transport/manifest/binary/full source hashes, externally pinned rehearsal entry and original binary execution. |

Qualified host producer: `6a4001b41d02822afd643756a555babbde58fea2`.
The exact original artifacts, not rebuilt substitutes, were downloaded and their
GitHub ZIP digest, two identical transport tar files, manifest, executable,
parity lock and all 701 source blobs were verified. Every one of the seven
executing Python adapters is included and runtime hash/module-origin checked.
The externally pinned rehearsal entry SHA-256 is
`362e9760432af637dfeb97eba8becedbc7a260e40c543b03326c59c6ce06721b`;
entry: `deployment/locks/nsl-limited-read-v1-6a4001b41d02822afd643756a555babbde58fea2.json`.
Detailed counts, binary/transport hashes, scopes and CI identities are in
`docs/slices/r15_s02_read_isolation_evidence.json`.

| Measurement scope | Statement | Branch | Result |
| --- | --- | --- | --- |
| Frozen Rust Core | **99.00%** (22,532/22,759) | **98.03%** (3,084/3,146) | PASS; LLVM warnings 0. |
| New Platform Rust READ host, all four source files | **95.92%** (634/661) | **97.50%** (156/160) | PASS against separate Platform 95%/94% policy; LLVM warnings 0. |
| NSL Python, exactly one local invocation this Slice | **99.28%** | **98.11%** | 2,391 passed. |
| Whole Platform checkpoint | **98.29%** | **96.79%** | 24,059 passed, 245 conditional skips; all 5/5 commands pass. |
| READ Python package, Linux CI | **99.00%** | **97.25%** | 207 passed, one original-admission test deferred to separate consumer. |
| READ Python package, Windows CI | **98.51%** | **95.41%** | 198 passed; nine PostgreSQL-only cases and one original-admission test deferred. |

These coverage scopes are separate. Rust uses the frozen qualified R13
statement-line/branch measurement contract, fresh executable-owned profiles,
and no scope exclusions. All 701 measured inputs match the producer and
current source bytes. The whole Platform checkpoint exercised the unchanged
runtime code from `ff082d50`; the only later source correction adds a missing
adapter to the bundle inventory and an inventory regression assertion. The
complete preparation/host CI was rerun on final producer `6a4001b4`.

- [READ host producer CI](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48765138324): Linux and Windows success; pinned fmt, clippy, test, complete preparation/READ tests, fixed-Oracle full Result byte comparison and exact release binary execution.
- [Full preparation CI](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48765138315): Linux and Windows success; entire test selection/package coverage retained.
- [Original artifact admission consumer](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48766397755): Linux and Windows each ran the original externally admitted executable, completed READ with exactly one provider call, then recovered duplicate delivery without reexecution. Both report one passed, zero skips/errors/failures. The deferred original-entry case is therefore executed on both platforms; all nine PostgreSQL-only cases execute on Linux.
- The original Linux bundle also passed the same positive functional admission test on this Ubuntu 20.04 host. Its producer separately verifies glibc 2.31 compatibility and Ubuntu 20.04 loader behavior.
- PostgreSQL races, atomic Result storage failure, state/lease fencing, restart and rollback are isolated; the owned loopback container and secret file were removed, with no persistent volume created.

The original failed consumer run `48766069515` is retained as diagnostic history:
its hash/admission stage passed, but fresh CI lacked the pytest `test/` parent.
The successful consumer adds that directory without changing the producer,
entry, hashes or runtime behavior. A prior unadmitted producer is similarly
retained; completing its missing runtime-adapter inventory required the final
producer above, not relaxation of the source check.


The remaining production gate still requires the actual tenant and protected
operating configuration reference, a production composition/admission with
current authority, and the approved bounded production observation. This
rehearsal entry explicitly declares `production_admission: false` and rejects
the production realm. Synthetic tests and offline repository signature
verification are not production acceptance. No later Slice is started.
