# W80-CA00Z-A.9Q Installed Post-HR-Commit ACK-Loss Acceptance

- Date: `2026-12-31`.
- Status: `CLOSED_INSTALLED_POST_HR_COMMIT_ACK_LOSS`; installed ACK-loss acceptance `GRANTED`.
- Parent: [A.9 acceptance reconciliation](mybee_phase1_w80_ca00za9_acceptance_evidence_reconciliation.md).
- Entry: [P.3 installed payroll](mybee_phase1_w80_ca00za9p3_installed_payroll_acceptance.md).
- Parent A.9 `NOT_GRANTED`; Stage B `BLOCK`.

## Boundary

Existing I.5 proves component post-commit process loss, and I.6 proves an
installed HR outage with explicit redrive. Neither is installed response loss
after an actual HR commit. Close only this missing boundary, not DR/AG or the
entire parent. No DGX, new product handler, table, queue, worker, permission,
immutable admission or runtime fault switch.

Reuse H.4 public setup/independent source approval/confirmed month and I.6
public entitlement, leave request, independent organization approval and HR
consent. Inputs select a single leave class/day to isolate one cancellation
event. Inputs are not authority; only public AE commands and actual WC/EOS/HR
handlers create business state. Existing installer-root/initial credential
bootstrap exceptions remain explicit. SQL observations are SELECT-only.

An external, temporary TLS forwarding gate targets only the pinned cancellation
event/path. It forwards the original service token and body to actual HR using
the canonical CA and hostname. It validates the real 200 ACK, independently
observes the committed HR receipt/ledger, then closes the publisher connection
without returning that response. No synthetic success or mocked owner exists.
Later attempts wait until released. The gate records identity/hash/metadata
only, not tokens, bodies, private keys or credentials. It is acceptance tooling,
not a deployment component or a product dependency.

The host's container-to-host ephemeral-port path was unavailable in R1. Do not
change firewall policy: use a bounded non-root temporary forwarding container
on the existing Compose service network, using the already pinned HR image,
read-only test source/TLS mounts and a private control directory. Before dropping
the real response, the host independently verifies its receipt with SELECT and
hash-binds that observation through a private file handshake. No service grant
or synthetic owner response is introduced. This test apparatus has no published
host port and is removed by the existing Compose finalizer, including failures.

## Acceptance Order

1. Focused gate framing, identity, actual-response validation, opt-in and cleanup
   tests; maintain existing HR 98% statement /96% branch floors.
2. Verify unchanged product/build inputs against the existing clean P.3 OCI
   images; bind changed external harness bytes separately. Never relabel images.
3. Reuse canonical Compose/OpenBao/signed trust and isolated nine-DB setup.
4. Public provision/leave approval; pause publisher, approve a cancellation with
   independent HR consent, and pin its actual event ID/hash.
5. Recreate only the existing publisher with a private temporary URL/host
   override. Capture actual HR commit + discarded real ACK + EOS PENDING and
   retryable `EOS_HR_EFFECT_DELIVERY_UNCONFIRMED`. No direct outbox update.
   Public inspection is already APPLIED once HR's receipt exists; only delivery
   remains PENDING. Do not falsely require AWAITING_EFFECT after the HR commit.
6. Stop publisher, retain committed receipt/ledger hash, and restart existing
   owners/workers. Release forwarding; require the same event PUBLISHED with
   unchanged HR receipt/ledger and one compensation pair only.
7. Public effect/remaining-quantity read and explicit exact replay; changed
   identity must not be accepted. Original document/ledger remain immutable.
8. Consecutive `001_` Playwright images, private DEBUG evidence, source/receipt
   hashes; stop temporary gate and remove only this run's schemas/containers/
   networks/volumes. Compare all nine pre-existing public/schema inventories.

Failure receipts remain visible. Bare parent PASS, owner outage, process restart
alone, or a unit transport fake cannot grant this named installed acceptance.
Fresh Full Gate and parent closure are not implied. No push is performed.

## Preserved Attempts

R1 FAIL: the host forwarding port was unreachable from the publisher; no
installed ACK-loss acceptance. Source hashes, 16 partial screens and nine-DB/
Docker zero-residue receipts remain under the `w80-ca00za9q-*-r1` report paths.

R2 FAIL: actual commit/response loss, pending publication and restart/replay
checks passed, but the harness recreated the publisher to restore its temporary
URL before the final canonical bootstrap check. That reset its Docker startup
log to one bootstrap while the other three workers retained two. Retain the
24 screens and actual fault observation; do not reinterpret this as overall
PASS. Defer removal of the temporary forwarding configuration to canonical
cleanup instead of changing the repeated-bootstrap assertion. Product source,
authority, retry policy, immutable admission and thresholds remain unchanged.

## Installed R3 Evidence

`reports/deployment/mybee-w80-ca00za9q-installed-ack-loss-r3.json` is PASS with
actual OpenBao, Compose, PostgreSQL, RustFS and unmocked Playwright. Product
images retain their original clean source `0415ed46`; external harness bytes
are bound separately at base head `3f1d1574` in
`reports/quality/w80-ca00za9q-installed-r3.db.json`. Full OCI-context/builder
equivalence passes; no current-head image rebuild or release promotion is
claimed. New acceptance-tool source is not yet committed.

1. Public provisioning, organization/history review and one-day annual leave
   approval run through existing AE/WC/EOS/HR. Public cancellation requires
   independent organization approval and HR consent. No business authority is
   seeded directly in SQL.
2. The actual HR receipt and compensation pair are committed before the real
   200 ACK is discarded. EOS records attempt 1 as PENDING with no publication
   timestamp and `EOS_HR_EFFECT_DELIVERY_UNCONFIRMED`. Its public inspection is
   already APPLIED, correctly distinguishing HR effect from EOS delivery.
3. Actual owner/worker restart yields two real 502 responses during recovery.
   They are forwarded unchanged, not converted into fake success. The existing
   retry policy reaches PUBLISHED on attempt 4 with the same event ID/hash,
   exact same HR ACK/receipt and unchanged committed receipt/ledger hashes.
   No manual redrive, recovery-history append or retry-limit change.
4. Exactly one new HR receipt and one RELEASE/USE_REVERSAL pair; original
   document and CREDIT/RESERVE/USE history remain immutable. Signed service
   balance reads return the original 1,440 available minutes, zero reserved.
   Repeated public requester reads and the unprivileged admin refusal pass.
   Altered identity/ACK/hash and framing negatives are focused/component
   evidence, not mislabelled as new installed negative cases.
5. All four canonical workers renew heartbeat and repeat startup token
   bootstrap; SIGNED_ONLY admission has zero accepted mock tokens. Temporary
   forwarding configuration remains until canonical cleanup so repeated-start
   evidence is preserved. No product fault switch or permanent service exists.
6. Nine existing public-row/schema inventories are unchanged, executed source
   bytes are unchanged and new runtime/schema residue is zero. Docker containers,
   networks and volumes are zero, including the temporary forwarding container.

Screens: `reports/mybee/w80-ca00za9q-nex-hr-history-a139cc396a21/`, 24 consecutive
private PNGs from `001_` to `024_`. Captures `017_` and `019_` were visually
reviewed before/after restart. Their identical user-facing completed state is
intentional; actual delivery PENDING/PUBLISHED is proved by API/DB receipts, not
by a screenshot label alone. DEBUG evidence is retained privately at
`reports/private/nex-hr-history-a139cc396a21/`; raw credentials/keys are not
published. Existing evidence is retained, not counted as runtime residue.

## Quality And Parent Decision

- Focused TLS/control/assembly/negative guards: 40 PASS,
  `reports/quality/w80-ca00za9q-focused-r6.xml`.
- Existing cancellation/history/custody/transport regression: 72 PASS,
  `reports/quality/w80-ca00za9q-regression-r2.xml`.
- Ruff, Node syntax and CLI no-opt-in admission checks PASS. The CLI's
  SOURCE_ADMITTED receipt is explicitly not installed acceptance.
- Ownership: 2,180 files, resolved missing/duplicate 0/0; prior raw inventory
  unowned/multi-owned counts remain 324/78. Evidence:
  `reports/quality/parallel/w80-ca00za9q-ownership-r2.json`.
- Fresh HR Slice Gate: 5/5 PASS, 1,050 PASS /1 existing separate I.6B opt-in
  skip. Statement 99.5688416211555% /branch 98.65384615384616%, unchanged
  98%/96% floors. Actual PostgreSQL component flags are enabled, with nine-DB
  existing public/schema inventories unchanged and zero new residue.
  `reports/quality/w80-ca00za9q-nex-hr-r1.{gate,coverage}.json` and
  `reports/quality/w80-ca00za9q-nex-hr-r1.db.json`. Existing 852 warnings are
  retained. Contract validation, golden-journey and product dependency audits
  pass; no schema, admission/lock, permission, exclusion or threshold change.

Derived index: `reports/quality/w80-ca00za9q-closure-r1.json`, binding actual
installed reports, unchanged critical source bytes, screenshots and fresh HR
Gate. Exact reviewed source is privately archived at
`reports/private/w80-ca00za9q-r3-source/`. This is an evidence index, not a signed
release attestation or a claim that source-equivalent images were rebuilt.

Repository Full Gate, DGX, commit and push are not performed in this Slice.
Parent A.9 stays NOT_GRANTED and Stage B BLOCK pending consistent installed
backup/restore and explicit AG HR observation. This is not payroll calculation,
new HR workflow development or a parent-closure decision.
