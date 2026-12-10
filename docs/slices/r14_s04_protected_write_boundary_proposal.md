# R14-S04 — Protected Rust WRITE execution boundary proposal

Status: USER APPROVED: separate test-only host/durable ports and isolated PostgreSQL. Implementation and qualification are in progress.
At the decision point, no mutable live execution or qualification was claimed.
The following contract was approved before implementation.

## Required scope and preserved identities

The Slice plan requires a sole Rust live WRITE owner in a protected test
environment: Voucher Draft CREATE, Project CREATE and UPDATE/deactivate,
Membership ADD / ADD_MANY / REMOVE, approval suspend/resume, duplicate
idempotency, injected unknown commit, verification failure and trust failure.
Every case must assert expected business state and zero unexpected residue.

Preserve Oracle `28a949ec96581cbdc52c8133527b23bb5b72ee0a`, frozen native
libraries `8352c9eefd89d28ca242198fc2d14316a342b5fd`, parity lock SHA-256
`0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074`, historical
Primary wheel SHA-256
`a89ce5fde1a32749565ba0906a2f1faf1d440ff6db2dfc07c0b2a581378507cb`, and all
previous bundle/admission entries. Platform baseline is
`69878dfc1dda81d6cced429f4076ea36db83299f`.

## Structural evidence and decision

* Only two Platform native executables currently exist: the admitted READ host
  and the admitted WRITE Shadow host. Both explicitly prohibit live WRITE.
  Expanding their mode or changing their owned source invalidates their
  immutable admission. R14-S03 observations are not authority for a new call.
* Frozen `RuntimeEngine.prepare_controlled`, `ControlledPrefix.suspend`,
  `ApprovalResumeCoordinator.resume` and `RuntimeEngine.execute_approved`
  already provide the required native orchestration. The non-Clone resume
  handoff cannot be synthesized from a Shadow comparison result.
* `ControlledWriteServices` requires actual policy, idempotency, requested
  evidence, WRITE provider, outcome evidence and verification adapters. The
  existing `SqlAlchemyNslWriteEvidencePort` persists WRITE_REQUESTED only;
  it is not a native `WriteOutcomeEvidencePort` or an outcome receipt store.
  Generic executable-step results do not establish the native requested-record
  and outcome-record binding or durable receipt contract.
* Platform has existing protected approval request/evidence sources,
  idempotency storage, EOS command/verification adapters and actual PostgreSQL
  tests. The old protected resume worker uses the Python
  `FileControlledStatePort`. A native cross-process checkpoint/claim/outcome
  implementation must be explicit rather than substituting in-memory state.
* Project/Membership provider routing must preserve the admitted contracts and
  existing EOS governed command APIs, rather than using direct SQL mutations
  as the WRITE provider.

The proposed decision is an additive, Platform-owned protected WRITE host and
separate TEST-ONLY bundle/admission. It uses frozen native orchestration and
Platform-owned durable ports over a private, bounded, authenticated broker.
Existing production backend selection and the two Shadow hosts are unchanged.
This introduces a live execution and persistence boundary not specified by the
plan; the user requested a stop for important decisions.

## Proposed execution contract

1. Explicit test enablement, externally pinned host admission, exact binary
   digest and test database identity checks precede all mutable activity.
   Authenticate current principal and validate signed Skill/package/trust,
   contract, tenant and operation bindings independently in native execution.
2. Native performs the READ/CHECK prefix and canonical WriteIntent. It
   suspends through durable Platform checkpoint/approval ports. Resume uses
   current principal, protected issuer proof and atomic versioned
   claim/release/consume. Missing or inconsistent authority fails closed.
3. Native `execute_approved` owns policy/preconditions, idempotency identity and
   retention, WRITE_REQUESTED receipt, provider invocation, durable outcome
   receipt and post-WRITE verification. Platform adapters only implement its
   actual ports; Python does not run its Controlled WRITE coordinator for the
   same operation.
4. Reuse existing storage contracts where they are compatible. Add AE-owned
   migrations/adapters for any missing durable native checkpoint/claim and
   outcome receipt obligations; do not represent an in-memory acknowledgement
   as durable evidence or overwrite unrelated Python runtime state.
   Persist complete native identity/record bindings and validate them on load,
   with immutable conflict checks and atomic claim ownership/version rules.
5. Transport credentials/endpoints remain host-owned. A broker session binds
   execution, tenant, business operation, node, principal and contract and
   allows only registered operations. It provides no arbitrary HTTP/SQL port.
   Credential screening, byte/depth/call bounds, safe error paths and the
   established explicit cancellation/awaited cleanup contract remain required.
6. Preserve frozen REUSED/PENDING behavior: no new native provider call and no
   synthetic success result. Duplicate cases assert the original business
   mutation count. Failure after dispatch is not rollback evidence; injected
   uncertainty remains UNKNOWN_COMMIT_STATE / RECONCILIATION_REQUIRED with
   zero automatic WRITE retries. Verification failure preserves COMMITTED.
7. Test-scoped fault adapters may withhold a real committed response, return a
   mismatching authoritative verification read, or reject trust. Record the
   injected boundary and actual business state; do not fabricate provider or
   database receipts. Fault switches remain disabled outside the test harness.
8. Fixtures precede execution. Subsequent business transitions use admitted
   APIs/processes. Assertions may read SQL; declared cleanup removes only the
   unique disposable schemas using the established protected-test pattern; immutable deletion guards remain enabled. Assert state before and
   after cleanup, including approval, checkpoint, evidence, outbox and business
   rows. Do not label this automatically as a production Golden Journey.

## Protected environment finding and proposed choice

Current process has none of `NEX_AE_TEST_DATABASE_URL`,
`NEX_EOS_TEST_DATABASE_URL`, `NEX_OA_TEST_DATABASE_URL` or
`NEX_WC_TEST_DATABASE_URL` configured. The repository has only `.env.example`,
not a local `.env`; it contains placeholder passwords. No PostgreSQL container
is running and the default local TCP port 5432 is not reachable. This does not
prove that a separately configured remote protected environment is absent.
No credential values or customer endpoints have been collected or printed.

Recommended default: create an isolated, ephemeral local PostgreSQL test
instance on a separately allocated loopback port, with service-specific test
roles/databases (`nex_ae_test`, `nex_eos_test`, and OA/WC test databases where
required), apply the actual Platform migrations and run the real EOS/OA/WC
services/adapters. Persist no credentials in source, NSL wire or reports.
Record database/service/image/migration identities and unique run evidence.
Do not use SQLite or mocks as substitutes for the protected PostgreSQL/live
provider acceptance. The alternative is an existing approved protected
configuration supplied by path, without pasting credentials into chat.

## Planned verification after the decision

| Scenario | Required observations |
| --- | --- |
| Voucher Draft CREATE | One transaction/draft/outbox, correct lines/references, COMMITTED and verified |
| Project CREATE / UPDATE / deactivate | Correct authoritative state/revision and no extra operation |
| Membership ADD / ADD_MANY / REMOVE | Correct member set; batch atomicity and one provider call |
| Suspend/resume | Actual durable checkpoint/approval, current proof/principal, atomic single consumption |
| Duplicate / payload conflict | No second business mutation; frozen native disposition and conflict rejection |
| Commit unknown injection | Real dispatch count, actual business-state assertion, no automatic retry |
| Verification failure | Original COMMITTED retained and verification failure visible |
| Trust failure | Rejected before reservation/storage/provider side effects |
| All cases | Unique scope, explicit expected changes, cleanup and zero unexpected residue |

Use focused boundary/negative tests, risk-escalated Platform Checkpoint and
changed-file thresholds, the exactly-once NSL local quality command, unchanged
Oracle/parity gates, separate Core/host Rust coverage, and Linux/Windows
producer plus original-binary admission CI. Protected live PostgreSQL evidence
must be executed explicitly rather than inferred from CI skips.

Requirement scope: NSL-RUST-WRITE-001..012, NSL-RUST-IDEM-001..008,
NSL-RUST-COMMIT-001..004, approval/checkpoint/trust and artifact requirements,
NSL-RUST-CUT-001 and NSL-RUST-DIFF-010. This proposal does not mark any global
requirement implemented or authorize production cutover.

## Historical decision checkpoint: Project creation (approved)

At this historical checkpoint, R14-S04 paused for a verified business-contract mismatch.
No live business provider call has occurred. The 115-test R14-S03 baseline
passes; the new native prototype builds with pinned Rust 1.99.1 / locked
frozen dependencies. The isolated PostgreSQL instance received the baseline
AE/EOS/OA/WC migrations. New migration 2518 and the draft ports are not yet
qualified, and no R14-S04 quality/coverage/CI PASS is claimed.

Evidence in the current Platform source:

* `services/nex-eos/nex_eos/dependencies.py:707` constructs the installed
  `EosGovernedProjectService` with `allow_legacy_project_create` controlled by
  `NEX_EOS_ALLOW_LEGACY_DIRECT_PROJECT_CREATE`, default `0` (disabled).
* `services/nex-eos/nex_eos/project_operations.py:260` rejects that direct
  create path with HTTP 410 / `EOS_PROJECT_DIRECT_CREATE_RETIRED`.
  The service class's historical constructor default is still True, so
  hand-constructing a service without the installed bootstrap flag would
  accidentally test a different admission from the current runtime.
* `tests/test_nex_eos_mybee_project_application_approval.py:832` explicitly
  verifies the retirement rejection. It is not a Rust regression.
* `project_application_api.py` exposes current CREATE, REVISE, SUBMIT and
  REQUEST_APPROVAL operations; `project_application_approvals.py:702`
  materializes the approved Project through its owning EOS transaction.

Recommended acceptance mapping: retain direct PROJECT.PROJECT.CREATE as a
retirement negative, and exercise current Project Application submission and
WC approval through admitted native/provider APIs until an actual Project is
created. Assert approval lineage, actual project/business state and cleanup.
A submitted application alone is not a committed Project creation. Keep the
Oracle, old corpus, parity lock and existing admissions unchanged; record this
current Platform business-flow mapping separately from frozen NSL semantics.
Do not enable the legacy switch silently to turn the planned success case green.
An explicitly selected test-only legacy compatibility case is an alternative,
but it must not be represented as current installed-path acceptance.

The user approved the recommended current Application/approval mapping. Implementation drafts
remain uncommitted and unavailable through ordinary backend selection.

## Historical decision checkpoint: live evaluation time (approved)

The user approved the current Project Application mapping. Work resumed and
migration 2518 was applied to the isolated AE test database. The first live
integration exercised native prefix/CHECK, PostgreSQL checkpoint save, actual
WC decision authenticated through the PostgreSQL-backed OA service, native
claim/proof validation and consumption. No provider invocation occurred.

The intended Voucher success remains blocked at `$.decision`: input
`ControlledWriteOptions.now` is sampled before the child starts; current
business-precondition and policy evidence is necessarily observed/issued later.
One reproduction has `input_now=2026-12-10T07:18:13.758565+00:00` and
`policy_evaluated_at=2026-12-10T07:18:14.055454+00:00`. The frozen Guard correctly
rejects future evidence (`POLICY_NOT_CURRENT`, then business-currentness if
policy were corrected alone). Its immutable Runtime calls the policy port
inside `execute_approved` but receives one explicit earlier `now` value.
This is an adapter/live-clock contract issue, not a reason to weaken the Guard
or rebaseline the Oracle. No quality, parity, coverage or CI PASS is claimed.

The following host contract was subsequently approved by the user:

1. After authenticating current issuer/principal and binding the exact operation,
   collect actual current policy and provider precondition evidence. Keep the
   issuer's original evaluated/observed timestamps and expiry unchanged.
2. Sample an actual host guard evaluation time after that collection. Bind an
   invocation-local snapshot to execution/tenant/business operation, principal,
   node/tool/contract, payload/intent, current policy version and current
   authorization revision. It is single-use and cannot authorize another call.
3. When frozen `WriteGuard.authorize` invokes the actual policy port, query the
   current authorization/policy source again. Return the previously issued
   decision only if the complete request and current facts/revisions are still
   identical and it remains valid at the actual return time. Reject any drift,
   expiry, slow/late reply or binding mismatch before reservation/provider;
   do not silently refresh timestamps, widen TTL, or fall back to an ALLOW.
4. Retain the frozen Guard's own exact binding/TTL checks using the post-collection
   evaluation time and preserve provider atomic precondition enforcement. A
   blocked/consumed resume is not an automatic retry or another WRITE permit.
5. Add tests for delayed policy delivery, exact TTL boundaries, revision/scope/
   principal drift, mismatched intent/contract, one-time snapshot consumption,
   provider calls=0 on rejection and normal real PostgreSQL execution. Retain
   Oracle 28a949e, Core 8352c9e, parity lock and all existing admissions.

This adds an explicit host time/revalidation contract. The alternative is to
hold R14-S04 while redesigning the native live-clock API in a separate, reviewed
artifact; the existing frozen Runtime and its locks must not be overwritten.
Current drafts remain uncommitted and the live instance is stopped pending
this decision, retaining its isolated volume and private configuration.

The user approved the live-clock snapshot/revalidation proposal. The first real
Voucher Draft suspend/claim/commit/outcome-receipt/verification case now passes
with provider calls=1 and scoped PostgreSQL cleanup verified. R14-S04 remains
in implementation, and full gates/coverage/CI remain pending.

## Test-only installation boundary — approved correction

The final broad Checkpoint exposed the existing MyBee activation inventory
closure over ordinary AE migrations. The user approved continuing with the
recommended separate test-only installation boundary. Preserve ordinary head
2517 and all45 old locks. The new AE-owned protected schema SQL and explicit
installer are outside ordinary migration discovery; only a reviewed SQL digest,
exact test role/database and unique disposable schema can install it. A separate
ledger binds the installation without writing schema_migrations. Old activation
tests and the actual PostgreSQL flows pass after this separation. Final quality
and artifact admission evidence remains required before Slice completion.
