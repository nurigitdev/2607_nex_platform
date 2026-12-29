# W80-CA00Z-A.9I.4 Public Cancellation Entry Audit

- Status: `CLOSED_OWNER_ENTRY_BOUNDARY`; A.9 `NOT_GRANTED`, Stage B `BLOCK`.
- Date: `2026-12-29`.
- Approved predecessor commit: `d18853e7`, containing only I.1/I.2A/I.2/I.3.
  I.4 changes remain uncommitted. No push or installed activation is authorized.

## Source Findings And Decisions

1. I.2 deliberately admits owner preparation only under ADMITTED_INACTIVE.
   Public create/revise/submit must dispatch cancellation to the owner kernel,
   never directly author an approval or skip the fresh basis/quantity checks.
2. The frozen 46-document inventory already has a separate governed extension
   for cancellation. Retain that baseline; publish the typed extension through
   a versioned HR entry and validate policy/renderer/handler before ACTIVE.
3. The general Web field renderer cannot safely edit a cancellation target
   array. Add a dedicated original-leave/date/minute selection and confirmation
   component within the existing electronic-approval page. Browser supplies
   selectors and CAS only; actor/company/period/authority remain server-derived.
4. `eos_outbox` has no redrive command or durable failure history. Its current
   error/blocked fields are cleared on publication, so they alone cannot satisfy
   the approved recovery-provenance contract. Reuse that existing table with an
   additive bounded append-only recovery-history JSON column and DB protection.
   No new table, queue, process or synthetic business event is required.
5. Recovery is scoped to the same cancellation event, expected hash/attempt
   count, current same-company OA retry authority and an explicit reason. Keep
   total attempts and immutable payload identity. Each explicit recovery grants
   one more delivery attempt; a subsequent failure blocks again under the
   existing lifetime attempt bound. Fresh commands never infer retries from
   administrator titles or silently reopen a month.
6. Approval, application and delivery projections are distinct. APPLIED requires
   the actual signed HR inspection of the immutable receipt, even if an ACK-loss
   event is still BLOCKED. PUBLISHED without a proven HR receipt is invalid;
   APPROVED alone is not restoration.
7. Reuse signed AE/EOS/HR clients and existing WC approval/HR consent. Profile
   publication is opt-in and never backfills grants into existing accounts.
8. Preserve old v2 DTOs, immutable locks and prior evidence. New public contracts
   require an additive immutable admission snapshot and paired activation/
   rollback bindings before installed image promotion. I.5/I.6 remain separate.

## Implemented Product Boundary

- Typed AE entry converges on existing EOS create/revise/preview/submit/cancel
  handlers and the I.2 kernel. Only selectors, reason and revision CAS originate
  in the browser; current OA/employee/company and original authority stay owned
  by EOS/HR. The original leave is never cancelled or edited in place.
- Renderer v2 has a dedicated original/date/minute editor, remaining quantities,
  explicit confirmation and submission, independent organizational APPROVAL and
  mandatory HR CONSENT. Query caches are session-scoped; recovery is shown only
  with its explicit operational action. Tenant user creation offers the two
  explicit cancellation profiles while retaining ORDINARY_USER as the default.
- HR inspection is signed EOS-only, bounded to a 60-second observation, with a
  PostgreSQL REPEATABLE READ/read-only snapshot and 3-second statement timeout.
  It resolves affected months from frozen authority dates, not worker wall time.
- EOS migration `2584_eos_outbox_recovery_history` extends the existing outbox
  with a bounded append-only JSONB history and DB UPDATE/DELETE protection.
  Recovery binds actor, current OA revision, HR inspection, reason hash, event,
  payload hash, expected attempts and prior failure. It never resets attempts.
  Each explicit redrive authorizes one additional attempt, at most 32 recoveries;
  another delivery failure blocks again. No table/queue/process is added.
- Confirmed recovery receipts retire the UI request nonce; an unconfirmed POST
  or status response keeps it for exact replay. Subsequent explicit recovery of
  a newly blocked attempt uses a new identity.
- Review hashes preserve current authority/policy/choices but exclude lookup
  timestamps and derived volatile hashes. Public PostgreSQL submission advances
  the clock between preview and submit; real drift is still refused.

## Admission And Installed Configuration

The initial I.4 v1 compatibility candidate is retained. The active v2 snapshot
also adds the two explicit OA user-create profile enum values discovered by the
OA contract regression. All other OA fields and predecessor paths/HR v2 schemas
are preserved. Existing accounts receive no implicit grants.

- Self action: `hr:leave:cancel`; operator action:
  `hr:leave-cancellation:retry`. Neither profile grants the other action or HR
  approval authority. Existing AE-to-EOS and EOS-to-HR signed grants gain only
  their reviewed action/read deltas; retired WC-to-HR delivery is not restored.
- Unchanged READ operation/transitive security projections are re-admitted as
  artifact admission v7, manifests v9, signed checkpoint v16, registry/runtime/
  coordinator v17 and allocation coordinator v11. The 18 admitted capabilities,
  signed Skill/package bytes and NSL wheel/compiler/runtime are unchanged.
  The Product consumer adds only the exact v7 admission path to its strict
  allowlist; unknown versions and whole-file hash drift remain rejected.
- Compose, OCI context inventories, AE Containerfile, image builder and current
  installation guard bind that same release. Prior files remain available for
  exact historical replay; a lock-only rollback against a changed API is denied.
- These are configuration/admission proofs, not an OCI build or installed PASS.
  I.6 must provision the current signed service grants and tenant opt-in catalog,
  then verify real sessions, images, delivery and restart.

## Verification Ledger

| Evidence | Result and scope |
|---|---|
| `reports/quality/w80-ca00za9i4-postgres-r7.xml` | 2 PASS; actual OA/WC/EOS/HR isolated schemas, signed TLS AE/EOS/HR legs, public AE draft/revise/cancel/review/submit, real WC decisions, HR application, ACK-loss recovery and revocation |
| `reports/quality/w80-ca00za9i4-postgres-r7.db.json` | All nine public DB snapshots unchanged; isolated-schema cleanup is asserted by fixtures |
| `reports/quality/w80-ca00za9i4-nex-hr-r2.gate.json` | 5/5 PASS, 860 tests, statement 99.483440% / branch 98.387097%; thresholds 98% / 96% unchanged |
| `reports/quality/w80-ca00za9i4-nex-eos-r2.gate.json` | 5/5 PASS, 3,965 passed / 92 existing opt-in skipped, statement 96.765962% / branch 94.098169%; thresholds 95% / 94% unchanged |
| `reports/quality/w80-ca00za9i4-release-focused-r1.xml` | 37 PASS; exact immutable release, unchanged packages, rollback/refusal, both OCI contexts and staged startup loaders |
| `reports/quality/w80-ca00za9i4-facade-regression-r1.xml` | 120 PASS; AE/current-entry and existing setup/review/installed orchestration regressions |
| `reports/quality/w80-ca00za9i4-context-trust-r2.xml` | 59 PASS; current installation and shared OCI/trust contracts |
| `reports/quality/w80-ca00za9i4-eos-hardening-r2.xml` / `w80-ca00za9i4-eos-refusals-r3.xml` | 108 / 49 PASS; dependency, auth, scope, CAS, malformed owner and recovery refusal probes, not mocked authority acceptance |
| `reports/quality/w80-ca00za9i4-final-unit-r4.xml` | 95 PASS; final new EOS/AE refusal, catalog and strict consumer vectors |
| `reports/quality/w80-ca00za9i4-web-r4.json` / `w80-ca00za9i4-web-profiles-r5.json` | 291 PASS at two workers, then 30 PASS including explicit administrator profile choices and unchanged ordinary default |
| `reports/quality/w80-ca00za9i4-poststyle-api-r1.xml` | 80 PASS after import-order/literal-only cleanup; signed PostgreSQL r7 also rechecks that final source |
| `reports/mybee/w80-ca00za9i4-ui-r3/receipt.json` | Focused mocked-browser PASS, four `001_`-prefixed desktop/mobile screenshots, no page overflow or raw authority display; not installed acceptance |

TypeScript checking, production Vite build, strict compatibility builders and
schema/example/OpenAPI validation pass. Existing non-blocking Starlette/httpx,
SQLite adapter and frontend bundle/directive warnings remain; thresholds and
timeouts are not weakened.

`reports/quality/w80-ca00za9i4-closure-r2.json` cross-checks the owner Gate,
PostgreSQL, browser-unit and screen receipts and binds the 88 changed source
inputs. Its installed/Repository Full Gate flags remain false; earlier receipts
and the initial consolidation are retained.

## Preserved Failures And Remaining Work

- Preserve initial PostgreSQL receipt-field failure, interrupted over-broad test
  transport drain and successful bounded HR-only component reruns. This fixture
  does not invent an ACK for unrelated AE business events; those remain untouched.
- Preserve EOS owner Gate r1: 3 legacy test-double contract mismatches, 3,911
  passed and 92 existing opt-in skips. Extend the catalog double with its real
  document type and the session double with the new recovery SELECT. Do not
  weaken production admission to accommodate incomplete doubles.
- Coverage previews combine r1 data with focused hardening only to locate the
  remaining branches. They are not a clean full owner Gate or acceptance receipt.
- Preserve default-worker Web timing failures and the focused retry-mock Promise
  contract failure. Bounded workers and conformant test ports are used for the
  rerun, with the same assertions and timing criteria.
- Earlier screen receipts are retained; r3 uses the exact requested `001_`
  filename prefix. Those mock captures are never installed/public-session proof.
- The release builder refused a not-yet-effective timestamp before 09:30 UTC;
  it was rerun after the boundary without bypassing that guard. Exact v7 Product
  admission was then registered without wildcard version inference.
- I.5 still owns concurrent cancel/close/adjust/original-delivery, rollback,
  restart/ACK-loss and zero-residue protected matrix. I.6 owns real installed
  OA/browser PKI, numbered real-traffic Playwright/DEBUG, OCI and Repository Full
  Gate. Neither the two owner-component cases nor mocked screenshots close these
  boundaries or parent A.9.

I.4 is CLOSED at its owner-entry/configuration boundary. Proceed next to I.5,
not a parent closure or an unapproved OCI/Repository Full Gate run. The only new
commit in this work is the separately approved predecessor freeze `d18853e7`;
I.4 remains in the worktree and nothing has been pushed.
