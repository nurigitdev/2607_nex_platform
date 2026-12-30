# W80-CA00Z-A.9M-A Generic Electronic Approval Draft Creation Concurrency Closure

- Date: `2026-12-31`.
- Status: `CLOSED_SOURCE_AND_PROTECTED_POSTGRES`; parent A.9 `NOT_GRANTED`; Stage B `BLOCK`; subsequent installed M proof is linked below.
- Entry: preserve M-r1 FAIL, identical-input 200/200/200/409 and zero-residue proof.
- Scope: generic EOS header/revision initial creation, not a history/M scenario path.

## Frozen Boundary

Reuse the existing EOS SQLAlchemy transaction and PostgreSQL transaction-scoped
advisory-lock pattern already used by account catalog, accounting periods and
legal-entity bindings. Normalize identity first, then serialize by tenant/document
before the absent-row SELECT FOR UPDATE. Keep lock lifetime inside the same
transaction that inserts the header and immutable first revision.

Keep owner/content comparison, catalog checks, row locks, revision uniqueness,
changed-request rejection, database protection and existing error mapping.
Do not catch arbitrary integrity errors as successful replay or add retry loops.
Prepared cancellation and normal non-financial/history/leave documents use the
same creation boundary. No new migration, table, queue, process, external API,
OpenAPI field, immutable lock or permission grant is required.

## Acceptance and Evidence Scope

1. Unit/default SQLite behavior remains compatible; PostgreSQL lock ordering and
   normalized tenant/document key are verified separately. SQLite is not proof
   of concurrent absent-row safety.
2. Actual PostgreSQL uses independent transactions. Hold the same advisory lock,
   start four public AE creation requests, observe real blocked backends and no
   initial document lookup, then release. All four return the same one-row
   header/revision identity and content hash.
3. Preserve rejection of changed payload, another requester, revision identity
   collision and ungranted/cross-Tenant reads. Same document UUID in another
   authorized tenant has an independent identity/lock.
4. Failed transactions release the lock and append no partial header/revision.
   Reconnect/reconstruct the owner repository and HTTP application against the
   same database, then exact replay returns unchanged stored rows. Two independent
   verification processes additionally rebuild the owner API and current OA
   source. These probes are not new deployed processes or OCI/container restarts.
5. Reuse existing public AE/history approval and actual OA/WC/EOS component
   setup. Component setup, transport forwarding/test tokens and storage observers
   remain explicitly component, never relabelled signed Compose installation.
   Product mutations use public AE or existing owner repository commands, not SQL
   business inserts/updates or fabricated positive approval receipts.
6. Verify migration inventory/replay, test DB/role identity, bounded lock/query
   timeouts, read-only public snapshots and zero isolated schema residue.
7. Preserve related non-financial/leave/cancellation/history regressions and HR
   statement >=98% / branch >=96%. No exclusions/threshold weakening or merging
   focused coverage into the old Full Gate.

## Installed Resume Boundary

At the original M-A checkpoint, the admitted EOS image `6f3dd32b` still contained
the race. A source/actual PostgreSQL PASS could not fix those bytes. Parent M could resume only after a reviewed
clean-source EOS image rebuild and deployment source/lock identity reconciliation;
the original M four-success assertion remains intact. No automatic commit/push
or parent A.9/Stage-B acceptance is granted by this corrective.

## Implemented Boundary and Verification

Only `services/nex-eos/nex_eos/electronic_approval_documents.py` changes in the
product: 17 added lines. `_revision_identity()` still normalizes input before
the transaction. The new private query helper follows the existing PostgreSQL
`pg_advisory_xact_lock(hashtextextended(:scope, 0))` pattern and a domain/tenant/
document key. It runs before `_document(..., for_update=True)`. Other dialects
keep their previous behavior. No existing integrity-error or semantic check is
removed, and read-only historical snapshot isolation is not changed.

Actual PostgreSQL uses the existing EOS default READ COMMITTED isolation,
independent sessions, 20-second statement/10-second lock deadlines and a
controlled 100ms lock-timeout negative. The observer holds the document key,
observes four distinct blocked PostgreSQL backends, and proves no initial header
lookup happened before release. Both one- and two-person source inputs return
four identical successful DRAFT projections with one header and one revision.

The two short-lived restart probes receive private test-schema DSNs over stdin,
not arguments or receipts. Each opens fresh EOS/OA engines, reconstructs the
existing OA effective-authorization source against persisted OA data and the
owner API/repository, and replays the original command. Process IDs differ and
the same row snapshot/projection is returned. No grant, source or positive
approval receipt is injected by a restart probe.

Current receipts:

- `reports/quality/w80-ca00za9ma-focused-r2.xml`: 24 passed, unit/SQLite compatibility.
- `reports/quality/w80-ca00za9ma-document-regression-r1.xml`: 394 passed across
  catalog/document/workflow, AE facade, history, leave and cancellation contracts.
  Its separate focused document coverage is not an owner Gate or merged coverage.
- `reports/quality/w80-ca00za9ma-postgres-r2.xml`: six actual PostgreSQL cases PASS.
- `reports/quality/w80-ca00za9ma-postgres-r3.xml`: six PASS, including separate
  process replay in both population variants.
- `reports/quality/w80-ca00za9ma-compatibility-postgres-r1.xml`: eleven PASS;
  repeats all six current corrective cases plus existing history approve/reject/
  revise/multi-stage and actual four-owner cancellation/independent HR consent.
- Each corresponding `.db.json` confirms unchanged nine public/schema inventories
  and zero residue. These are explicit component tests, not signed Compose.
- `reports/quality/parallel/w80-ca00za9ma-ownership-r1.json`: 2,166 test files
  exactly once; no resolved missing/duplicate ownership.

Fresh owner Gates run serially with separate coverage files. Both complete all
five commands: tests, threshold check, contract validation, Golden-journey audit
and product-dependency audit. Thresholds, exclusions and assertions are unchanged.

| Owner | Pytest | Statement | Branch | Unchanged floors |
|---|---|---|---|---|
| EOS | 4,064 passed, 92 explicit opt-in skips | 34,898/36,058 = 96.7829607854013% | 9,670/10,270 = 94.15774099318404% | 95%/94% |
| HR | 901 passed | 3,280/3,297 = 99.48437973915681% | 978/994 = 98.39034205231388% | 98%/96% |

Receipts: `reports/quality/w80-ca00za9ma-nex-eos-r1.gate.json` and
`reports/quality/w80-ca00za9ma-nex-hr-r1.gate.json`, each with its own
`.coverage.json` and `.db.json`. Both DB receipts confirm unchanged executed
source, nine public/schema inventories and zero residue. The EOS opt-in skips
are not positive PostgreSQL evidence; the separate eleven-case actual-DB suite
above supplies that proof. Warnings remain recorded, not counted as failures.

## As-Built Closure and Non-Claims

`reports/quality/w80-ca00za9ma-closure-r1.json` is a derived index binding the
current working-tree files to base HEAD `63e3a762`, the original M-r1 FAIL,
focused/regression/actual-DB receipts and both fresh owner Gates. It verifies
the executed critical-source byte hashes against current files; this is not an
exact-head release or image-build receipt. Contract, database, deployment and HR
product bytes are unchanged. No new Docker resources or provider requests were
needed. Ruff, new-test formatting and `git diff --check` pass.

M-A closes only the generic initial-create source/PostgreSQL concurrency boundary.
No OCI image was rebuilt, signed installed journey or Repository Full Gate was
re-executed, old Full Gate coverage was merged, commit was made or push was sent.
At this M-A source checkpoint, parent M still required reviewed EOS image
promotion and the same installed journey; its subsequent proof is linked below.
Parent A.9 acceptance remains NOT_GRANTED and Stage B remains BLOCK.

## Preserved Contract Clarifications and Failures

Existing `electronic_document_revision_hashes()` deliberately excludes the
supplied revision UUID from business content identity. Same document/owner/content
with a newly supplied UUID returns the existing stored revision; it does not
allocate one. A revision UUID already belonging to another document still fails
the existing unique constraint and rolls back the new header. Both behaviors
are explicitly tested without modifying hashes or constraints.

The first focused run had one new test assuming every changed UUID must conflict;
it was aligned to that existing content contract, not by changing the product.
The first actual PostgreSQL run had four PASS and two new-test failures because
POST DRAFT does not carry the GET audit projection's `admission` field. The
unapproved-authority assertion now calls the existing GET API. Its failure and
zero-residue receipts are retained as `w80-ca00za9ma-postgres-r1.*`; M-r1's
original installed 409 also remains unchanged. No concurrency assertion, timeout,
permission, existing test or threshold was weakened to obtain PASS.

## Subsequent Installed Follow-Up

The separate M/M-B work rebuilt clean `e44f31ca` images and passed the original
installed four-copy assertion as M-r5. Its actual Compose identity, separate
SELF menu/route correction, own-data/restart/replay and cleanup proof are linked
in [M installed closure](mybee_phase1_w80_ca00za9m_installed_employee_self.md)
and `reports/quality/w80-ca00za9m-closure-r5.json`. This later receipt does not
alter M-A's original source/DB evidence, old installed FAILs or Full Gate IDs.
