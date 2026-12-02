# NeX MyBee W80-CA00M.10A Spend Execution and Evidence Review Bridge Closure v1.0

## 1. Purpose

W80-CA00M.10 proved Tenant provisioning, organization authority, proposal
review, and sequential business approval in the installed product. The live
journey then stopped with `EOS_VOUCHER_SPEND_BINDING_REQUIRED` because the
Product Preparation runtime attempted to create a VoucherCandidate directly
from the approved proposal.

That transition violates the closed W80-CA00L lineage:

```text
Approved BusinessProposal
  -> ApprovedDocumentEnvelope
  -> explicit SpendExecution
  -> admitted private Evidence
  -> VoucherCandidate
  -> accounting approval
  -> immutable PostedJournal
```

This amendment closes the product bridge without fabricating a SpendExecution
inside a smoke runner and without restoring the retired direct proposal-to-
voucher path.

## 2. Decisions

1. Final business approval creates authority to spend; it does not prove that
   an expense occurred.
2. Product Preparation enters `WAITING_SPEND_EVIDENCE` after final business
   approval.
3. The requester explicitly records the actual execution date, amount, source,
   and Project allocation under the approved envelope.
4. Evidence payload is stored through the existing AE private object-storage
   boundary. EOS stores only admitted metadata, hash, size, and opaque object
   reference.
5. The existing EOS SpendExecution API owns DRAFT, RECORDED, EVIDENCE_READY,
   replay, allowance, Project authorization, and evidence integrity.
6. A typed EVIDENCE_READY receipt is persisted in the existing generalized
   Product wait/event envelope. No new wait table or queue is introduced.
7. VoucherCandidate v3 creation requires the exact SpendExecution semantic
   hash, bound amount, and evidence-set hash.
8. Product runtime code must not contain Tenant IDs, fixed amounts, fixed
   Project counts, M10 identifiers, or test object references.

## 3. Product Boundary

### 3.1 EOS

- Reuse `FINANCE.SPEND_EXECUTION.CREATE`, `RECORD`, `ATTACH_EVIDENCE`, and
  `GET`.
- Add only an owner-scoped envelope query if restart-safe UI projection cannot
  be obtained from an existing operation.
- Preserve the W80-CA00L allowance, Project, owner, object-ref, duplicate, and
  replay guards.

### 3.2 AE Runtime

- Add `WAITING_SPEND_EVIDENCE` to the existing Product Preparation state
  registry.
- Add `REQUESTER_SPEND_EVIDENCE_REVIEW` and
  `SPEND_EVIDENCE_SUBMITTED` to the generalized wait/event contract.
- Persist the typed provider receipt in the existing event payload.
- Resume the same RuntimeJob mechanics used by proposal and voucher review.
- Create VoucherCandidate only after strict receipt admission.

### 3.3 AE Facade and Web

- Provide an authenticated owner-scoped SpendExecution facade.
- Reuse the existing attachment upload and RustFS-compatible storage path.
- On an approved proposal, show an explicit cost-execution and evidence form.
- Require execution date, amount, currency, Project allocation, source kind,
  evidence type, and one uploaded evidence object before submission.
- Stop after EVIDENCE_READY while Product resume creates the voucher draft.

## 4. Compatibility

- Existing Product checkpoints remain immutable and readable.
- Existing proposal-review, business-approval, voucher-review, and accounting-
  approval events keep their current event payload shape.
- Legacy direct proposal-to-voucher checkpoints remain historical replay data;
  new installed execution cannot create them.
- No new table or queue is introduced. Migration
  `2520_ae_spend_evidence_review_resume` only extends the existing generalized
  wait/event and Product checkpoint CHECK constraints with the admitted spend
  review state and event values.

## 5. Acceptance

The amendment closes only when all of the following pass:

1. final business approval produces `WAITING_SPEND_EVIDENCE`, not a voucher;
2. missing, stale, cross-Tenant, cross-owner, or malformed evidence fails
   closed;
3. DRAFT and RECORDED SpendExecution cannot create a voucher;
4. exact evidence submission replay returns the same execution and one resume
   job;
5. EVIDENCE_READY creates exactly one spend-bound VoucherCandidate v3;
6. restart and ACK-loss resume from persisted wait/event state;
7. actual PostgreSQL, RustFS, and authenticated Playwright evidence pass; and
8. the parent W80-CA00M.10 installed journey resumes without fixture or
   scenario residue.

## 6. Implementation Order

1. typed SpendExecution consumer and VoucherCandidate v3 binding;
2. generalized Product wait/event contract extension;
3. Product Preparation state transition and strict resume admission;
4. authenticated AE facade and owner UI;
5. focused unit, regression, PostgreSQL, RustFS, and Playwright checks;
6. parent W80-CA00M.10 protected installed journey replay.

## 7. As-Built Status

Status: `CLOSED / PROTECTED INSTALLED ACCEPTANCE PASS`

- Added a typed EOS SpendExecution consumer and spend-bound
  VoucherCandidate v3 contract while preserving v2 replay compatibility.
- Added `WAITING_SPEND_EVIDENCE`,
  `REQUESTER_SPEND_EVIDENCE_REVIEW`, and `SPEND_EVIDENCE_SUBMITTED` to the
  existing Product Preparation wait/event lifecycle.
- Added an authenticated AE facade that revalidates the approved proposal and
  envelope, records the execution and private evidence metadata, and resumes
  the existing Product RuntimeJob only from a stable `EVIDENCE_READY` receipt.
- Added requester UI for execution date, source, Project allocation, and one
  protected evidence upload. The UI cannot create a VoucherCandidate directly.
- Extended the G7 and M10 runners so live acceptance records evidence before
  waiting for the voucher draft and verifies exact replay and lineage.
- Added no database table, queue, fixture fallback, Tenant-specific branch, or
  M10 product-runtime value.
- Extended the strict D04 Journal receipt contract with the paired,
  validated SpendExecution identity and terminal state while preserving
  fail-closed handling for partial or unknown result extensions.
- Reconciled the resume activation lock, transaction result serialization,
  spend-bound voucher receipt, and accounting authority boundaries found by
  repeated installed execution.

Pre-installed verification:

- focused Python: `142 passed`;
- focused AE facade: `30 passed`;
- focused Node/Vitest: `18 passed`;
- AE Web TypeScript typecheck: `PASS`;
- EOS actual PostgreSQL protected smoke: `PASS`, zero residue;
- AE Slice Gate: `7302 passed`, `57 skipped`; statement `96.40%`, branch
  `94.52%`; contract, ownership, transition, golden, and dependency audits
  `PASS`.

Protected installed acceptance on exact implementation head `15fdc045d7dc`:

- canonical OCI release set: `9` images, `9` manifests, `9` non-root images,
  `12` background-process checks, complete release set `PASS`;
- AE verified-product overlay image:
  `sha256:928d59cd360571acdc53876762aec73ae67851a22df2a6ec6e837358b5f6f994`;
- actual OA, AG, AE, CX, MO, WC, EOS, and WA test PostgreSQL: `8` databases,
  `226` current migrations;
- actual provider: `Qwen3.8-Flash-Next`, immutable revision
  `hf:fc694b54fb0174e0913e6adf86691ef85a4ead47`;
- sequential business approval: `2` stages, followed by one explicit
  SpendExecution and one immutable evidence object in `EVIDENCE_READY`;
- exactly one VoucherCandidate, one immutable PostedJournal, one acknowledged
  Workspace result, and three distinct approval principals;
- post-restart database cardinality, lineage, access-history identity, IA
  result projection, and the visible `전표 등록 결과` surface all restored;
- post-restart pending AE RuntimeJobs, WC deliveries, and EOS outbox rows: `0`;
- authenticated Playwright evidence: `15` screenshots under
  `reports/mybee/w80-ca00m10-tenant-to-journal`;
- cross-Tenant denial, exact replay, restart recovery, and zero residue:
  `PASS`.

