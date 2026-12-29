# W80-CA00Z-A.9I.2 EOS Governed Cancellation Workflow

- Date: `2026-12-29`.
- Status: `CLOSED_EOS_OWNER_KERNEL_I3_NEXT`.
- Source base: `78f7c0f7c8ef630c6bf96bac23ee2b6023f221e1` plus the retained
  uncommitted I.1/I.2A foundation and this additive implementation.
- Parent A.9: `NOT_GRANTED`; Stage B: `BLOCK`.
- No commit, push, DGX call, installed Compose/OCI or Playwright acceptance is
  granted by this record. Repository Full Gate remains a later parent boundary.

## Product Composition

[Owner service](../../services/nex-eos/nex_eos/hr_leave_cancellation.py) reuses
the [I.2A basis resolver](../../services/nex-eos/nex_eos/hr_leave_cancellation_basis.py).
The requester supplies only the typed original reference, selected effects,
minutes and reason. Current OA, active employee/company, original EOS approval,
HR-applied receipt/ledger, original entitlement period and month state remain
owner-derived. No period inference, cross-owner SQL, permission fixture or
current-balance substitution is used.

The existing electronic-document aggregate and immutable revision store retain
the separate cancellation draft. Owner review/revision uses existing CAS checks;
explicit submission uses current organization candidates and a frozen generic
approval line. Every policy must require requester-excluded organizational
APPROVAL and blocking `hr_approver` CONSENT. WC claims/decisions and the existing
document-signoff finalizer retain current OA and SoD checks.

The internal owner preparation entry accepts only the reviewed
`ADMITTED_INACTIVE` cancellation definition. It is not a general
`allow_inactive` public option. Ordinary catalog ACTIVE admission remains
denied; ordinary public document creation cannot create this draft and generic
public workflow submission cannot bypass owner preparation. No cancellation
preview/facade/UI route is activated here. I.4 must provide reviewed public
contracts, readiness and activation after I.3's HR consumer is complete.

## Atomicity And Replay

1. Document submission and scoped approval case/signoff persistence share one
   EOS transaction through existing repositories/coordinator. WC publication
   occurs only after commit. A failed WC call or lost ACK leaves a recoverable
   committed submission; owner replay republishes the existing active case.
2. Submitted revision/content and nominated approvers cannot change on replay.
   An old preview is not reused as fresh authority. Draft correction appends a
   revision; submitted/rejected revisions retain existing terminal semantics.
3. Final approval locks original committed leave operations in stable ID order,
   then queries all COMMITTED cancellation authorities for that original
   document, including undelivered outbox rows. Submit also rechecks remaining
   quantities, but does not reserve them before terminal approval.
   Cumulative writes explicitly require PostgreSQL `READ COMMITTED`; unsupported
   snapshot isolation fails closed rather than assuming an immutable row lock
   refreshes an earlier transaction snapshot. The actual PostgreSQL suite also
   checks that refusal.
4. The final decision rechecks HR facts, original-period month state, current OA,
   employee/company and immutable definition/policy/line bindings. Overlapping
   requests cannot both consume the same remaining minutes. A failed observer
   rolls back terminal case/document/decision and child/outbox together.
5. Successful approval stores a separate `eos.hr-leave-cancellation.v1`
   authority under the existing immutable `hr_effect_authority` result key,
   and emits the existing reference-only HR outbox event. The v2 decoder remains
   strict; the new [cancellation source](../../services/nex-eos/nex_eos/hr_approval_effects.py)
   is explicit, not a catch-all legacy schema change. Original approval,
   RESERVE/USE and original source/outbox remain unchanged.

The existing HR-only `GENERAL.ELECTRONIC_APPROVAL_EFFECT.GET` owner endpoint now
declares the explicit v2/cancellation source union. The installed dependency
factory selects the reader from the committed operation, never from a failed
v2 parse. Cancellation reads require SIGNED admission even in a mock-enabled
test profile. Existing v2 models and normal v2 service-read behavior stay exact.
This closes the HR consumer's owner-read dependency before I.3; it does not
activate public cancellation input or HR restoration.

[New immutable source admission](../../contracts/admissions/mybee/w80_leave_cancellation_eos_source_platform_compatibility.v1.json)
and [snapshot](../../domains/mybee/compatibility/platform.ca00za9i2.v1.lock.json)
extend the I.2A predecessor with only the owner GET response schema and five
new component schemas. The generator rejects unrelated owner/v2 changes and
checks the immutable predecessor against its sealed admission. All old bytes
remain preserved; only the mutable active compatibility alias advances. The
historical I.2A builder tests now reproduce their exact old EOS bytes in an
isolated root while separately validating the current active lock.

The [2583 migration](../../database/nex-eos/migrations/2583_eos_hr_cancellation_lookup.sql)
adds only a partial index on tenant/original-document for committed
cancellations. Lookup reads at most 4,097 rows; more than 4,096 requires bounded
owner review and fails closed, never truncates a successful quota calculation.
No table, queue, process or business backfill is added. Migration replay,
original immutability and index use are verified in isolated PostgreSQL schemas.

## Fresh Verification

- Actual OA/WC/EOS/HR PostgreSQL with signed loopback TLS basis reads: seven
  cases pass (`w80-ca00za9i2-postgres-r9.xml`), including both directions of
  signed TLS reads and exact v2/cancellation HTTP source decoding. These are owner-component
  proofs, not installed Docker/public browser acceptance.
- Both the original leave and cancellation resolve candidates through actual
  EOS organization and current OA repositories; no canned candidate authority
  hash is supplied in the final positive PostgreSQL journey. Existing helper
  defaults remain component/unit-only. Catalog/policy setup uses owner commands;
  legacy helper HTTP legs remain component transports, not installed OA PKI.
  The two new owner read legs use real loopback TLS and locally signed test
  tokens. Business changes use owner commands/decisions, not direct SQL;
  SELECT assertions, migration DDL and isolated-schema cleanup are separate.
- Cases cover pending originals, partial quantity, independent organizational
  approval/HR consent, rejection, current OA revocation, cross-tenant/owner
  denial, exact replay, revised drafts, WC ACK loss/reconstructed composition,
  concurrent distinct cancellation requests, undelivered quota accounting,
  stale submit, atomic submission/finalization rollback and index lookup.
- New dependency-fault unit probes: 21 pass; with the original workflow suite,
  36 pass. The final affected focused rerun passes 90 cases. Mocked inputs inject only component
  faults and are not counted as installed authority/acceptance.
- Existing v2/workflow/catalog/I.2A regression: 154 pass, one pre-existing
  opt-in protected PostgreSQL test skipped in the non-opt-in focused command.
- HR owner Gate after source admission: 799 pass, no skips, all 5 commands pass; statement
  `99.632230%`, branch `98.633257%` against unchanged `98%`/`96%` floors.
  The final helper delta only adds an optional real-candidate input for the EOS
  journey. All 35 HR product files remain byte-identical to that Gate's source
  inputs; default v2 helper behavior is unchanged and EOS rechecks it.
- Initial EOS owner attempt preserves three legacy minimal-document-double
  compatibility failures plus `93.969601%` branch coverage. Optional document
  type handling preserves the old protocol, while a real cancellation still
  cannot bypass owner submission. Denial/rollback/replay tests were added;
  thresholds and test ownership were not weakened. The final EOS Gate is a
  fresh full owner rerun, not a relabelled receipt or a coverage-only merge.
- Producer-baseline EOS rerun passes 3,883 cases with 92 pre-existing opt-in
  skips and all 5 commands. The final connection review then identified and
  closed the owner HTTP source contract above. R7 preserves the signed-claim
  attribute integration failure; the implementation uses the existing
  `token_kind` contract and fresh R8 passes. These baseline receipts are not
  substituted for the final source-admitted owner Gates.
- Contract tree validation passes: 313 schemas, 325 positive examples, 262
  negative examples and 11 OpenAPI documents. Twenty-eight new/historical
  compatibility and source-boundary tests pass, including signed-only refusal
  in a mock profile. New source admission passes without rewriting any old
  immutable snapshot or original v2 model.
- Full ownership inventory resolves 2,143 test files exactly once, with zero
  missing or duplicate resolved owners. All three new test files belong to EOS.
- Final EOS owner Gate R3 passes all 5 commands: `3,891 passed`, `92` pre-existing
  opt-in protected skips; statement `96.761258%`, branch `94.102564%` against
  unchanged `95%`/`94%` floors. New I.2 PostgreSQL tests are explicitly enabled,
  not hidden among the skipped older protected profiles.
- Final HR owner Gate R2 passes all 5 commands: `799 passed`, no skips;
  statement `99.632230%`, branch `98.633257%`. The requested `98%`/`96%` floors
  remain unchanged.
- R9 confirms 28 generated schema cleanup observations and unchanged snapshots
  of all nine existing public test databases. HR/EOS owner runs independently
  repeat public-snapshot equality checks. No business authority is injected by
  SQL, and no public database migration/backfill is performed.
- `w80-ca00za9i2-evidence-r1.json` binds final receipts and the 6,127 frozen
  source inputs, verifies the eight retained I.1 implementation hashes and
  preserves the I.2A snapshot/admission. Failed attempts remain available.

The I.2 affected schema/API/authorization Checkpoint consists of these two
owner Slice Gates, contract/admission regressions and actual four-owner
PostgreSQL/TLS acceptance. The repository-wide Checkpoint/Full Gate runners
were not executed or claimed. Coverage was not merged with supplemental runs.
The source remains an uncommitted working tree, not a clean release receipt.

Local evidence is under `reports/quality/w80-ca00za9i2-*`; private runner logs
retain the historical `w80-ca00za9h4c-i2-*` prefix. Credentials are not stored in
this document. Each actual DB run uses generated schemas, removes them, and
compares all nine existing public database snapshots.

## Remaining Boundaries

EOS approval is not HR restored-success. I.3 still must implement atomic
RELEASE + USE_REVERSAL materialization, cumulative HR conservation, company/month
serialization and net attendance evidence. I.4 still owns public preview/review,
effect status, retry/admission and public UI/API promotion. The owner source
GET contract is already admitted by I.2. I.5/I.6 own the
combined protected/installed acceptance and final parent Gate. This Slice does
not close parent A.9 or grant Stage-B entry.
