# R15-S01 — durable Result acknowledgement-loss recovery

Status: **USER APPROVED — IMPLEMENTATION IN PROGRESS**. Execution/storage, native planning and the
explicit isolated-requester Replay scope were approved. This is a newly observed
post-execution delivery boundary. The approved delivery-only recovery is being implemented.
Oracle28a949e, Core8352c9e, parity lock and prior admissions remain unchanged.

## Actual protected-test observation

The retired diagnostic probe ran the native compiler→real planning repositories
→Queue→Worker→protected PostgreSQL/OA/WC/EOS path. It injects acknowledgement loss
**after** AE commits and validates the exact RESUME RuntimeResult and Audit.
That probe was an explicit pre-decision observation, not an acceptance gate.
The implemented acceptance cases now live in `tests/test_ae_r15_s01_delivery.py`
and `tests/test_ae_r15_s01_delivery_units.py`.

Observed evidence (`reports/r15-s01/result-ack-loss.json`):

* Actual provider calls1; automatic WRITE retries0.
* Retained native Runtime statusCOMPLETED, WRITE commitCOMMITTED and post-WRITE
  verificationVERIFIED; durable outcome records1.
* AE Step stateRECONCILIATION_REQUIRED, ordinary StepResult count0 and terminal
  ProgressEvent count0. The fully validated native Result remains sealed in AE.
* The pre-decision generic Worker failure path treated a dispatched provider as a
  reason for reconciliation even when the final native Result is already known.
  This does not change the retained Core commit field to UNKNOWN, but it leaves
  the caller without completed delivery or an explicit delivery-only recovery.

Re-running native RESUME is not an appropriate repair: its approval claim may
already be consumed and WRITE phase attempts are fenced. Python fallback or a
new provider call would violate the approved ownership/retry contract.

## Recommended bounded contract

Add an **explicit delivery-only recovery action** for the admitted dev/test
profile, separate from native execution and approval resume:

1. Load and authenticate the already stored native Result, original Job/binding,
   Audit and exact receipt/hash linkage. Require the same tenant/subject, current
   verified principal and authorized result/Replay access, exact admission/Skill/
   package/plan/step binding, valid lease and data-policy retention.
2. Preserve the original native Result/status/commit/verification/Audit bytes.
   Record the delivery failure separately with a safe path and no diagnostic
   code. A known COMMITTED/VERIFIED result is not relabeled UNKNOWN because an
   ACK was lost. A genuinely uncertain recorded commit retains reconciliation.
3. Use a distinct persistent delivery fence/CAS to append only the missing
   terminal progress and AE StepResult/Queue handoff. A stored waiting result
   restores WAITING delivery; an approved final result delivers its actual
   terminal disposition. Duplicate recovery returns the same durable reference
   or rejects consistently, with no duplicate terminal event or StepResult.
4. The recovery composition exposes no Runtime execution, native RESUME,
   approval publication/claim, policy/reservation mutation or WRITE provider
   port. It does not invoke Python execution/fallback or retry WRITE. Tests
   must prove actual provider call count remains1 across recovery and retries.
5. If there is no fully validated durable Result, recovery refuses. Keep the
   original safe failure/reconciliation evidence for operator review rather
   than inventing success or inferring commit from timeout/delivery failure.
6. Restrict this to the new dev/test profile/admission. Production defaults,
   old producer sources/admissions and immutable Core stay unchanged.

The alternative is to retain the current review-only blocked/reconciliation
boundary and leave R15-S01 acceptance incomplete. This decision is needed before
implementing new delivery and persistent-state semantics, not before rerunning
an already approved WRITE.

## Verified since the prior decision

* Explicit `nsl:replay:read` is granted through actual OA only to the isolated
  requester, not shared roles or approvers. Current authority, tenant/subject,
  TTL, AES-GCM and independent reference/integrity hashes protect snapshots.
* Snapshot units39PASS; native/Worker/planning/snapshot focused units85PASS.
* Native READ0.1/0.2 and WRITE compare against observational Python with live
  WRITE0 during Replay. All four synthetic native wire/receipt fixtures replay
  exactly; cold WRITE decoder missing/type/extra-field cases pass. Four native
  compiler suites cover exact NSO/semantic hashes, diagnostics, limits/includes.
* Authority-revocation/cross-tenant/comparison-failure protected cases4PASS.
  A changed OA security projection after suspension correctly causes frozen
  checkpoint binding rejection, releases the claim and calls no provider.
  This existing Python/Rust rule is retained. With unchanged authority,
  comparison failure leaves COMMITTED/VERIFIED Primary results intact.
* Exactly one local NSL quality invocation:2391PASS, statement99.28%, branch98.11%.
* Fresh NSL Core CI: Rust run48694569313 and Python run48694572827, bothSUCCESS;
  Rust Linux/Windows gates and qualified Linux coverage completed successfully.

The new host's final coverage, full Platform checkpoint, new producer/admission
and its Linux/Windows CI are still pending. No R15-S01 commit or push has occurred.
R15-S02 remains untouched.

Final decision checkpoint: combined legacy/new regression324PASS / 0FAIL
(66.53seconds), native fmt/Clippy all-targets deny-warningsPASS. Revalidated
315original producer-owned sources and50locks unchanged. Fresh Core coverage
ZIP16479325512 SHA-256f98c382757ba66d6fba26fe48a1ceedc0325c3748e2053b75121b0a2d8540e3f
verified:22532/22759 statement proxy99.00%;3084/3146branch98.03%; LLVMwarnings0.
This is the frozen Core scope, not the unfinished new Platform host scope.
Owned PostgreSQL schemas/container/volume and private credentials were removed.


## Implementation closure

User-approved contract implemented and verified in R15-S01. The pre-decision
observations above are historical. See [final acceptance](r15_s01_native_primary.md#final-verification)
and [machine-readable evidence](r15_s01_acceptance.json) for original-artifact
CI, current authority, immutable Result delivery and cleanup proof.
