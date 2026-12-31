# W80-CA00Z-A.9R Installed Consistent Logical Backup/Recovery Acceptance

- Date: `2026-12-31`.
- Status: `CLOSED_INSTALLED_CONSISTENT_LOGICAL_DR` at R4;
  installed logical DR acceptance `GRANTED` only within the scope below.
- Parent: [A.9 reconciliation](mybee_phase1_w80_ca00za9_acceptance_evidence_reconciliation.md).
- Entry: [Q installed ACK loss](mybee_phase1_w80_ca00za9q_installed_ack_loss.md).
- Parent A.9 `NOT_GRANTED`; Stage B `BLOCK`.

## Scope And Admission

Reuse H.4 canonical OpenBao/TLS/Compose, independently reviewed source and
confirmed month; reuse I.6 public entitlement/leave/cancellation approval.
Restore a consistent logical bundle of this run's nine generated owner schemas
inside the existing nine test databases. Five owner APIs/four workers exercise
attendance approval delivery; the other four schemas prove schema/migration
recovery, not unrelated owner business journeys.

This is operator-driven logical schema cold recovery with retained custody and
object storage, not a new-cluster disaster, WAL/PITR, HA, OpenBao/RustFS recovery
or production least-privilege admission. Existing S145 five-owner policy and
immutable deployment locks remain unchanged. The current nine-owner installed
inventory supplies test identity/schema admission; it does not pretend to have
expanded the historical S145 policy. Reuse its generic logical backup executor,
archive manifest validation and isolated restore execution/probes under this
separate strictly owned namespace boundary.

No new owner/process/queue/table, permission, NSL or product handler. Business
state comes only from public AE commands and real WC/EOS/HR approval. Existing
installer-root/initial credential exceptions remain explicit. Operator DDL,
pg_dump and pg_restore are recovery mechanics, never fixture authority writes.
No restore may target public, dev, pre-existing business or another run's schema.

## Procedure

1. Admit all nine expected test database/user pairs, generated schema owner and
   common run suffix, current migration inventory and PostgreSQL/tool major.
2. Publicly approve leave and cancellation while publisher is paused. Preserve
   the actual unacknowledged outbox identity for post-restore delivery.
3. Stop all five owner APIs/four workers and verify stopped state. Hold SHARE
   locks across all owned tables in all nine databases; no merely sequential
   live dumps with unrelated snapshots are called consistent.
4. Capture full sorted row, migration, index, trigger/function and sequence
   fingerprints. Use real custom-format schema-scoped dumps, private libpq
   service/passfiles and immutable archive manifests. No password in argv or
   process-global PGPASSWORD. Compare frozen fingerprints after all dumps.
5. Reject a corrupted archive copy before any restore. Keep all original dumps
   and manifests unchanged in restricted private evidence.
6. After the complete bundle validates, rename only owned source schemas to
   quarantine; original destination names must be absent. Restore into those
   fresh isolated namespaces using original names, not SQL text rewriting.
   Explicitly CREATE the fresh empty namespace after absence admission:
   pg_restore's schema filter excludes the archive's CREATE SCHEMA entry.
   Enforce --schema, --single-transaction, --exit-on-error, --no-owner and
   --no-privileges; never --clean, --create or --disable-triggers.
7. Compare all nine restored fingerprints with the frozen originals before
   startup. Required database identity/migration/extension/SELECT probes pass.
   Original quarantine remains available until comparison, then only owned
   quarantine is removed. On failure, do not start business handlers; retain
   failed receipts and backups and clean only this run's owned namespaces.
8. Restart existing containers without recreate/reset of bootstrap evidence.
   Verify OA credentials/roles, finalized close, original history, restored
   pending outbox delivery and exactly one HR cancellation compensation pair.
   Replay the actual public entitlement input, not a synthesized approval.
9. Restart again and verify stored results/replay/no duplicate business rows.
   Finish existing historical-source/revocation checks, numbered Playwright
   captures, private DEBUG evidence and nine-DB/Docker zero-residue checks.

Recovery aliases are distinct libpq service names, but this rehearsal uses
fresh schemas in the same admitted test databases. Do not describe them as a
physically separate cluster. Private backup files are intentionally retained
evidence, not leaked runtime residue. Privileged test roles remain disclosed;
production backup roles/storage/RTO/RPO require their own acceptance.

## Gates And Parent Decision

Focused backup/restore/isolation/refusal/orchestration tests plus actual installed
PostgreSQL/Compose/Playwright prove this boundary. HR owner statement/branch
floors remain 98%/96%. Reuse the exact Q HR Gate if HR source, owned tests and
quality profiles are byte-identical; otherwise run a fresh owner Gate. No
threshold/exclusion reduction. A Repository Full Gate or AG observation is not
implied. No DGX, commit or push is part of this Slice's initial execution.

## Preserved Attempts

R1 FAIL before quarantine/restore: ConfigParser's default spaced delimiter is
not accepted by libpq's service-file parser. A connection-only probe with a
nonexistent schema reproduced line-2 syntax refusal without business queries or
mutation. Preserve the failed installed receipt, 16 partial screens and nine-DB/
Docker zero-residue receipt. Use ConfigParser's explicit
`space_around_delimiters=False`, not handwritten credential parsing, credential
fallback or a weakened backup check. Shared backup/restore code is unchanged.

The separate empty HR schema component first caught the schema-filter/CREATE
SCHEMA distinction before repeating the full business journey. Preserve that
failed component receipt; no installed acceptance follows from an empty-schema
round trip. The namespace is explicitly created only after the old owned source
has been quarantined and original-name absence has been verified.

R2 FAIL: nine archives were created, but the strict raw definition fingerprint
detected PostgreSQL 16's DDL reparse differences. Diagnostic replay of all nine
retained archives proved all base-table row hashes identical; differences were
AE CHECK definitions and EOS CHECK/one partial-index predicate. Reconstructing
current migrations reproduced the original hashes. PostgreSQL reparses an
array-wide varchar[]-to-text[] cast into element casts and flattens nested AND;
do not label this a data-loss event or ignore constraints/indexes.

Fingerprint v2 retains raw definition hashes as forensic evidence while binding
CHECK expressions and index predicates with PostgreSQL's own typed
`EXPLAIN (VERBOSE, FORMAT JSON, COSTS FALSE)` target output, never ANALYZE or a
regular-expression rewrite. Keep names, constraint kind/validation/deferrability/
inheritance and index method/key/include/collation/opclass/order/storage/unique/
null-distinct/validity/replica flags in the comparison. Functions, triggers,
columns, sequences and non-CHECK definitions remain strict. Record raw drift,
but require exact canonical metadata and row hashes; changed enum membership,
operators, uniqueness or validation must still fail. No product migration,
constraint, threshold or immutable deployment contract is changed.

The admitted expression profile is deliberately limited to a single-table
projection without child plans: subplans fail closed rather than comparing a
placeholder such as `$0`. Column fingerprints include type lengths, numeric
precision/scale, collation/domain, identity policy and generated expressions.
Physical dropped-column ordinal gaps are not treated as logical differences.
Native-expression diagnostics prove equivalent casts/AND flattening equal and
changed enum/operator expressions unequal; this is not a general SQL-equivalence
claim. Raw metadata remains retained separately.

The recovered authority is the latest quiesced cohort. There are no authoritative
writes after the backup cut and before restoration. This does not prove that
restoring an older OA backup preserves later revocations; current source
retirement/revocation is exercised again only after the consistent cohort has
been recovered.

R3 preserves PASS for all nine logical recoveries and the first public replay,
but installed acceptance remains FAIL: the second-restart heartbeat hook omitted
the current worker inventory and therefore selected the shared helper's legacy
Demo worker IDs. Correct only the R hook to supply `CURRENT_JOURNEY_WORKERS`
explicitly for both before/after queries; regression assertions require all four
current processes. Do not rename product workers, relax IDLE/freshness or extend
timeouts. Eighteen partial screens and unchanged nine-DB/Docker cleanup remain
failure evidence, not parent acceptance.

## Quality Evidence

- Native-expression diagnostic: actual PostgreSQL AE/EOS original and restored
  catalog fingerprints equal; changed enum/operator negative vectors differ;
  public snapshots unchanged and zero residue. Receipt:
  `reports/quality/w80-ca00za9r-definition-diagnostic-r2.json`.
- Empty HR namespace backup/restore component PASS, explicitly not installed
  business acceptance: `reports/quality/w80-ca00za9r-schema-component-r2.json`.
- Current four-worker hook/refusal/orchestration focused suite: 27 PASS,
  `reports/quality/w80-ca00za9r-focused-r12.xml`.
- Shared backup/restore plus H.4/I.6/Q/R runner regression: 137 PASS,
  `reports/quality/w80-ca00za9r-focused-regression-r14.xml`. One pre-existing
  Starlette/httpx deprecation warning; no product dependency change.
- Opt-in private public-command capture: 2 Node tests PASS,
  `reports/quality/w80-ca00za9r-node-r3.xml`.
- Full ownership inventory: 2,181 files resolved exactly once, zero missing or
  duplicate ownership. Existing raw inventory remains 324 unowned/78 multi-owned,
  resolved by unchanged quality routing, not by new exclusions. Receipt:
  `reports/quality/parallel/w80-ca00za9r-ownership-r1.json`.
- Q HR Gate reused, not re-executed: 4,673 owner/dependency files byte-identical,
  original gate/coverage/DB receipt hashes verified against Q's closure index.
  Original source `3f1d1574`; current base `e2c9c4fd`; 5/5 commands,
  1,050 PASS /1 existing I.6B opt-in skip. Statement `99.5688416211555%`,
  branch `98.65384615384616%`, unchanged floors `98%/96%`. No focused coverage
  merged. Receipt: `reports/quality/w80-ca00za9r-hr-gate-reuse-r1.json`.

## Installed R4 Results

Clean product image source remains `0415ed4618f0c76006c38d6362227bae2db48914`.
Full OCI-context/build-runner equivalence admits reuse of P.3 images; there is no
new image build. External uncommitted harness base is
`e2c9c4fd0eb6414def710ba465a001ce70da1d37`, with exact executed-byte hashes and
private source archive. No product handler, shared backup/restore module,
migration, permission, lock or threshold was modified.

| Boundary | Actual result |
|---|---|
| Installation | Actual PostgreSQL, OpenBao, RustFS, TLS/public AE, Compose and Playwright; no network mock or provider call |
| Coherent backup | Five APIs/four current workers verified stopped; all nine namespaces SHARE-locked; nine real custom archives/manifests and one bundle; frozen fingerprints unchanged across dump |
| Fresh restore | Nine fresh owned namespaces at original names after quarantine; 327 tables /4,879 rows identical before startup; migration, columns/type policy, constraints/indexes, triggers/functions and sequence fingerprints match |
| Restore probes | Four actual identity/migration/extension/SELECT probes for each owner; 36/36 PASS |
| Corruption | Altered archive copy refused before restore; original archive unchanged |
| Pending delivery | Publicly approved pending cancellation recovers with identical event ID/hash and becomes APPLIED/PUBLISHED through existing publisher/HR |
| Replay | Two captured accepted public entitlement requests replay to their original receipt; altered same-command reason returns 409; repeat after second restart |
| Immutability | Original approved document/ledger and confirmed month stay unchanged; one new cancellation receipt and exactly two compensation events; receipt total 3/ledger total 5 stay unchanged after replay/restart |
| Restarts | Existing containers restarted without force-recreate; all four current worker heartbeats renewed/IDLE; real credential login and public observations repeated |
| Current authority | Tenant Admin without HR scope refused; subsequent source rejection/correction/retirement and custodian revocation remain fail-closed; stored close remains readable at its existing access boundary |
| Balance | Current OA-signed service-token observation: available/usable 1,440 minutes, reserved 0, PROVEN_ENTITLEMENT_ONLY |
| Cleanup | All nine existing public snapshots/schema inventories unchanged; run-owned schemas/quarantines and Compose containers/networks/volumes zero |
| Screen evidence | 24 consecutive `001_`-`024_` PNGs with DOM/overflow assertions; restored state `018_`, second restart `019_`, retained close after source retirement `023_` visually reviewed |

Authoritative installed receipt:
`reports/deployment/mybee-w80-ca00za9r-installed-logical-dr-r4.json`.
Nine-DB, image-equivalence and executed-source guard:
`reports/quality/w80-ca00za9r-installed-r4.db.json`.
Screens:
`reports/mybee/w80-ca00za9r-nex-hr-history-ded29d871696/`.
Private DEBUG logs/replay input:
`reports/private/nex-hr-history-ded29d871696/`.
Private dumps/manifests/bundle:
`reports/private/nex-hr-history-ded29d871696-logical-backups/`.
Executed source:
`reports/private/w80-ca00za9r-r4-executed-source/`.
Restricted retained evidence is not runtime residue or a Git publication target.

Derived verification index: `reports/quality/w80-ca00za9r-closure-r2.json`.
It binds source, original/reused quality reports, failed attempts, dumps and
screen bytes. It is not a signed production release attestation. R1/R2/R3 and
the empty-schema component FAIL remain separate, not overwritten by R4.
The pre-format derived index r1 is retained; r2 binds final test whitespace and
documentation after the fresh 137-case regression. Executed runtime source,
images, backup and screen bytes did not change.

## Parent Decision

Close only row 17's consistent installed logical backup/recovery subset. AG HR
log/metric observation and final parent reconciliation remain open. Parent A.9
stays `NOT_GRANTED`; Stage B stays `BLOCK`. Existing Full Gate remains at its
original source; no new Repository Full Gate, DGX call, commit or push occurred.
Physical cluster restore, custody/object-store DR, stale-backup revocation
recovery, production roles/storage and RPO/RTO admission are not granted here.
