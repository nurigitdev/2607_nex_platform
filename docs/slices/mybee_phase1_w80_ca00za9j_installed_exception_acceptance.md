# W80-CA00Z-A.9J Installed HR Exception Approval-to-Effect Acceptance

- Date: `2026-12-30`.
- Status: `CLOSED`; parent A.9 `NOT_GRANTED`; Stage B `BLOCK`.
- Entry: I.6 installed r5 and Full Gate r5 remain source-bound, not relabelled.
- Scope: close only parent acceptance row 5's installed exception path.
- Provider: none. New product handlers, migrations, queues and processes: none.

## Source-Backed Reuse

EOS `hr_approval_effects` already admits `HR.DIRECT_ATTENDANCE.REQUEST` and
`HR.ATTENDANCE.ADJUST`. Its terminal observer derives employee/company authority
and immutable effect from the actual document revision and scoped decisions.
The existing EOS outbox publisher delivers a signed reference; HR resolves the
owner source and atomically stores its v2 receipt and attendance exception.

Reuse H.4 public Tenant/organization/employee/history provisioning, current OA
authorization, generic document catalog and independent WC approval. Reuse I.6
browser login, decision replay and numbered/hash-checked screenshot mechanics.
Only the acceptance harness receives an additive browser extension hook.

## Acceptance

1. Explicit public Role/Group provisioning grants the existing requester
   `hr:document:submit`; an old session is refused after authority change.
2. Public catalog review/admission/activation creates two typed definitions.
3. Actual Web review and independent approval cover direct-to-site, business
   trip, remote work, missing IN, missing OUT, device failure and correction.
4. One rejected document remains terminal with zero operation/effect/exception.
5. Public create/decision exact replay is stable; changed input conflicts.
   The existing workflow previews DRAFT only: repeated submit of a locked
   document is refused with `EOS_EA_WORKFLOW_CONFLICT`/409. Its case, revision,
   version and content must remain unchanged. This is a state-guard/no-duplicate
   proof, not successful submit replay or installed ACK-loss recovery.
6. Bounded read-only SELECT verifies each approved document's committed EOS
   operation, published outbox, typed authority and unique HR v2 receipt/exception.
7. Actual owner/worker restart and public replay preserve document and effect
   identity. Existing native history and closed-month snapshots remain unchanged.
8. Keep `001_` numbered PNGs, DOM assertions, hashes, private DEBUG evidence,
   original failure receipts and nine-database/Docker zero-residue proof.

Test fixtures supply inputs only. Business mutation uses Web/public AE. Existing
root/invitation credential bootstrap is explicitly separate. No authority receipt
is supplied by a test and no SQL business mutation is permitted. Current OA
authority never revives historical rights. Use future open dates, not an edit of
the already closed baseline month.

## Quality and Evidence

Run new harness and existing I.6/H.4 regression, deterministic browser-input
checks, ownership inventory and unchanged HR 98%/96% thresholds. Reuse admitted
product images only after checking product/build inputs are byte-identical;
retain original image/source IDs. The prior Full Gate is not a new exact-head
Gate, nor may focused coverage be merged into it. A harness-only supplement does
not warrant repeating the Full Gate solely to change labels.

Manual entitlement ADJUST, manager/group roles, reopen/reclose, broader privacy,
consistent installed DR and explicit AG observations remain outside this Slice.
If the existing product contract cannot execute this scope, retain failed
evidence and propose a separate minimal corrective before widening the work.

## As-Built Results

No product, schema, grant profile, immutable lock, threshold or worker changed.
The explicit test Tenant Role/Group is provisioned through public AE commands;
it is not a new platform permission default. The browser helper's optional
extension preserves I.6's default path. The new runner reuses H.4 cleanup,
signed Compose composition and I.6's bounded read-only PostgreSQL observer.

| Check | Actual result and retained artifact |
|---|---|
| Harness/I.6/H.4 focused regression | 78 passed; `reports/quality/w80-ca00za9j-focused-r4.xml` |
| Existing EOS effect/HR transport/day reducer regression | 41 passed; `reports/quality/w80-ca00za9j-effects-regression-r1.xml`; component tests, not installed authority |
| New Python runner coverage | 111/111 statements, 28/28 branches; `reports/quality/w80-ca00za9j-runner-coverage-r2.json`; not merged into repository coverage |
| Full ownership inventory | 2,161 files exactly once, zero missing/duplicate; `reports/quality/parallel/w80-ca00za9j-ownership-r1.json`; automatic platform ownership, no manifest relaxation |
| Product image reuse | `reports/quality/w80-ca00za9j-image-reuse-r3.json`; original image source `6f3dd32b`, unchanged OCI/product/wheel inputs; no image rebuild/relabel |
| Actual installed r3 | `reports/deployment/mybee-w80-ca00za9j-installed-exceptions-r3.json`, PASS; real OA/AE/WC/EOS/HR, signed source/delivery and existing workers; provider not contacted |
| Approved effects | Seven distinct kinds, seven COMMITTED operations/PUBLISHED outboxes and seven hash-bound HR v2 receipts/exceptions; exact source/employee/company/document/effect binding verified |
| Rejection | One terminal rejected document, zero HR operation/effect/exception; decision replay preserves identity |
| Locked submit | All eight documents reject repeated submit with the existing 409 state guard; GET confirms unchanged case/version/revision/content |
| Restart/replay | Actual owner/worker restart; exact create replay and changed-input refusal; identical effect snapshot, no duplicate; native history and closed month unchanged |
| Screens | 49 consecutive `001_` to `049_` PNGs; 44 structured DOM/hash receipts plus five inherited path-only captures independently byte-hashed |
| Cleanup | Nine test DB public row/schema snapshots unchanged; isolated schemas, containers, network and volumes removed; `reports/quality/w80-ca00za9j-installed-r3.db.json` |
| Derived closure | `reports/quality/w80-ca00za9j-closure-r3.json`; row 5 installed path CLOSED, parent A.9 NOT_GRANTED/B BLOCK |

Screens: `reports/mybee/w80-ca00za9j-nex-hr-history-9c91d8719ed9/`.
Restricted diagnostic evidence: `reports/private/nex-hr-history-9c91d8719ed9/`.
This five-owner HR journey does not claim that all owner APIs or AG observability
were exercised, nor does a running AE worker imply that an IA/LLM plan ran.

The harness was executed from the working tree based on `1f45ce9c`; its exact
file hashes and dirty-worktree status are retained in the image-reuse/DB receipts.
Do not label it a committed exact-head build. The reused Full Gate remains
`dd364a9e`/I.6 r5: aggregate 96.01323753663574%/94.15760079120368%, HR
99.21140430694571%/97.58551307847083%. HR source is unchanged and its 98%/96%
floors are rechecked against that original report. No fresh Full Gate or newly
measured full-owner coverage is claimed by this acceptance-only supplement.

Failed installed r1/r2 receipts and cleanup are preserved. R1 exposed a harness
selector mismatch with a required-field label; the accessible combobox selector
fixes it. R2 proved first submit succeeds but repeated submit is state-guarded by
the existing workflow's DRAFT-only preview. The harness now checks its explicit
409 and unchanged aggregate instead of inventing a successful-submit replay
contract. Product semantics and original requirements were not weakened to pass.

Parent rows 8, 9 (manual ADJUST), 11, 13, 16 and 17, and the installed ACK-loss
distinction remain open at their previously recorded scopes. No next Slice,
parent acceptance, Stage-B entry, commit or push is authorized by this record.
