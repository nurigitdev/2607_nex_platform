# W80-CA00Z-A.9H.3 Workforce Resolution And Receipt Reconciliation

- Status: `CLOSED_COMPONENT_AND_POSTGRES`.
- Entry: H.1/H.2 committed at `ae1da63af0cc46cc9a35f413860ab0264f223b9f`;
  H.2 actual OA/WC/EOS PostgreSQL gate: four PASS, 12 schemas removed, no public
  snapshot change. That commit excludes H.3 work; no push was performed.
- Parent A.9 installed acceptance: `NOT_GRANTED`; H.4: `CLOSED_INSTALLED_AND_FULL_GATE`; Stage B: `BLOCK`.

The [H.4 installed closure](mybee_phase1_w80_ca00za9h4_installed_reentry.md)
subsequently passes R12 and fresh Full R5 at `b7ff5c45`. This does not broaden
H.3's original component/PostgreSQL claims or implicitly grant parent A.9.

## Contract Decisions

The current LIVE history and HR v1 contracts remain the default when no approved
historical source overlaps the requested interval. Do not fabricate a LIVE
membership UUID or projection `source_version` from a document revision.
Historical evidence needs explicit provenance, and H.2 v1's covered population
does not by itself certify every employee in a company.

1. Preserve `OrganizationHistoryInput` v1 and its published JSON Schema bytes.
   Add `eos.organization-history-input.v2` with explicit reviewed coverage:
   `EXPLICIT_POPULATION` or `COMPANY_ROSTER`, and exhaustive PRIMARY membership
   windows for the declared population. The same public AE draft/revise,
   immutable revision, WC review and EOS finalization handlers are reused.
2. A v1 source proves its positive intervals only. It can prove a named employee's
   fully covered window, but cannot certify an entire pre-foundation company
   roster or turn an unexplained gap into known non-membership.
3. V2 coverage is an untrusted source claim until actual independent approval.
   Exhaustive windows distinguish a reviewed join/leave boundary from unknown
   history. They concern PRIMARY membership eligibility, not payroll, medical
   status or a complete employment/HR master lifecycle.
4. Preserve strict extra-forbidden HR v1 receipts. Add explicit roster/workforce
   v2 receipts containing typed LIVE or governed interval sources, verified H.2
   admission proofs, source-bound coverage and current-directory display-name
   labeling. Old clients/models must reject v2 rather than silently coerce it.
5. HR supports only the explicit v1/v2 families. Current identity, scope,
   query/company binding, complete-window checks, 60-second authority expiry,
   source pagination and revocation behavior remain mandatory.

## Read-Only Resolution

- Reuse existing history reduction, half-open interval boundaries, ancestry and
  subtree helpers. Read actual LIVE events by their original `effective_at`;
  never reinterpret earlier business validity as a recorded fact.
- In the same EOS repeatable-read snapshot, load bounded approved historical
  document revisions and revalidate definition, content, final case and every
  blocking decision through H.2's existing verifier. DRAFT/rejected documents
  are not authority. Current HR permission authorizes the scoped result, not
  unrestricted access to raw custodian documents.
- Join agreeing facts and retain every distinct source. Conflicting parents,
  PRIMARY memberships or explicit ends fail closed. Never silently prefer LIVE,
  a later independent approval, a name match or a current-directory snapshot.
- Only an explicitly reviewed `supersedes_document_id` chain selects a correction
  over its predecessor, and only inside the new source's covered interval.
  Cycles, unproven predecessors and conflicting independent successors refuse.
- Root coverage must span the observation interval. Completeness labels on a
  returned subset do not prove missing time; this also hardens the native-only
  workforce completeness calculation without changing history rows or Y-A/Y-B
  event semantics. `history_complete` remains independent of `period_complete`.
- Current OA/company authority is checked before history resolution. TEAM uses
  the existing current-leadership resolver and current company ancestry, never
  admitted historical leadership as a present grant. Historical resolution
  rechecks the current OA revision before returning its receipt.
- Source hashes bind query, current scope, graph/population/intervals, admission
  proofs and catalog activation revisions. Any changed source invalidates paging.
  Earlier HR day/month snapshots remain unchanged until a separate authorized
  recalculation/reopen command.

Resolution is bounded to 100 approved source documents per company, 20,000 native
history rows and 5,000 output intervals. Bounds refuse rather than truncate.
No new table, migration, service, queue, worker, model call or organization SoR
is introduced. Existing current projection/history transaction guards and DB
immutability remain intact.

Current consumption also requires the definition's ACTIVE effective window at
the current check time, not at the historical observation time. An ended LIVE
membership cannot override a later valid LIVE rejoin: retain both original IDs
in their respective intervals and corroborate the currently effective record.
An ended membership without a new effective membership still conflicts with a
positive historical claim.

## Rollback And Compatibility

Retiring a source definition through the existing authorized public lifecycle
disables its unsuperseded historical consumption. The approved document and
admission remain immutable audit evidence. Unsupported past windows return a
typed refusal rather than current-projection fallback. This is source-definition
level withdrawal; a standalone per-document withdrawal workflow is not introduced.

The v2 contract is additive and explicit. Update exact OpenAPI/JSON Schema
admission, preserving the H.2 versioned artifacts and signed Skill bytes. The
existing eight NSL READ operation contracts must remain unchanged under the
established strict equivalence builder. Do not relax hash, version, permission
or compatibility checks to make the new response selectable.

## Verification Plan

| Boundary | Required checks |
|---|---|
| EOS | Real public source review, pre-foundation refusal, v1 partial semantics, v2 coverage, join/leave, conflicts, corrections, retirement, paging, current leadership/revocation, no history mutation |
| HR | Strict v1/v2 decoding, proof/coverage/identity mismatch, unknown versions, expiry, mixed-page refusal, existing day/month use without duplicate capacity |
| PostgreSQL | Isolated actual owner databases, public AE source admission and real WC/EOS decisions, owner/consumer resolution, replay/reconnect, immutable histories and zero generated residue |
| Regression | Existing history, workforce, effect/attendance, source/setup and contract gates retained; HR statement 98% / branch 96% floors |
| Deployment metadata | Exact active pair, original rollback inputs, immutable predecessor files, unchanged Skill signatures/operations; no installed PASS inferred |

H.4 retains signed installed/public provisioning, actual worker delivery,
numbered Playwright evidence, process restart/rollback and parent re-entry.
H.3 component or PostgreSQL PASS alone does not close those boundaries.

## Implemented Surfaces

- `hr_governed_history.py` reads approved immutable source revisions and joins
  them with existing native reducers in the same read-only EOS snapshot. It
  verifies correction ancestry, every immediate predecessor's approval order,
  independent-source agreement, current activation and bounded coverage.
- `hr_historical_authority_contracts.py` provides explicit discriminated source
  provenance and strict proof/coverage binding. `owner_authority_client.py`
  consumes only the supported v1/v2 families. Day/month engines retain their
  existing storage and calculations; the existing workforce basis carries the
  interval provenance without multiplying employee capacity.
- Add the v2 source and receipt JSON Schemas and additive AE/EOS OpenAPI models.
  The published v1 source schema and v1 model semantics remain unchanged.
- Compatibility snapshot `platform.ca00za9h3.v1.lock.json` and exact semantic
  delta preserve H.2 at `ae1da63`. Strict READ admission v6, signed release
  metadata v15, registry file v16 (registry version 18), runtime/coordinator v16
  and allocation-coordinator v10 preserve all 18 existing capabilities, the
  eight READ contracts and signed package bytes. No HR NSL Skill is activated.
- Compose, Containerfile, both context inventories, current installation checks
  and active-binding regression use the same pair. Historical artifacts remain
  packaged and byte-preserved; rollback requires the original contract inputs,
  not a lock-only swap.

## Verification Ledger

| Evidence | Result / Scope |
|---|---|
| Core EOS/HR and existing workforce regression | 82 passed, `w80-ca00za9h3-core-final-r2.xml`; current-OA mid-resolution revision change additionally passes |
| New receipt contracts focused coverage | 100% statements and branches; `w80-ca00za9h3-core.coverage.json` |
| HR owner final Slice Gate | 678 passed, 16 explicit opt-in PostgreSQL skips; statement 99.58%, branch 98.33%; required 98%/96% floors unchanged |
| Active deployment-binding regression | 427 passed, 1 explicit unrelated PostgreSQL opt-in skip; `w80-ca00za9h3-active-bindings-r2.xml` |
| Current/historical contract admission | 26 passed; `w80-ca00za9h3-contracts-r2.xml` |
| Builders and strict write/drift orchestration | 60 passed; `w80-ca00za9h3-builders-final.xml` |
| Final receipt/static-schema checks | 21 passed; `w80-ca00za9h3-receipt-contract-final.xml` |
| Product deployment audit | PASS, zero issues; `w80-ca00za9h3-product-runtime-audit.json` |
| Exact-once ownership inventory | PASS, 2,123 test files, zero resolved missing/duplicate; `parallel/w80-ca00za9h3-ownership.json` |
| Ownership regression | 48 passed; `w80-ca00za9h3-ownership-regression.xml` |
| Static contract validation | PASS: 313 schemas, 325 examples, 262 negative examples, 11 OpenAPI specs |
| EOS final owner Gate | 3,765 passed, 93 explicit opt-in PostgreSQL skips; statement 96.73%, branch 94.07%; `w80-ca00za9h3-eos-final-slice-gate.json`; existing 95%/94% floors unchanged |
| Actual OA/WC/EOS PostgreSQL | 2 passed, no skips; `w80-ca00za9h3-postgres-final.xml/.json/.log`; six isolated schemas removed and all public snapshots unchanged |

The PostgreSQL test reuses H.2's identity-admitted isolated schemas, dynamic
migration inventory and public-schema before/after snapshots. Only synthetic
source input is authored; public AE draft/submit plus actual persisted WC/EOS
decisions produce authority. HR consumes the real component HTTP response.
Foundation identity/policy setup uses owner repositories inside isolated schemas;
it is not proof of signed installed/public provisioning. Engine reconnect is
not a process/container restart. Native history remains read-only. Generated
schemas are removed on success/failure; public rows/indexes/triggers/migration
versions must remain unchanged. Existing development roles are not evidence of
production least privilege; credentials and raw DSNs are excluded from receipts.
The final PostgreSQL receipt fingerprints 45 changed/new source files. The
isolated inventory is computed from migration files: OA 25 migrations, WC 17,
EOS 83; no migration head is hardcoded in the test. The current public schema
is deliberately not migrated by this component gate.

The final EOS run covers `hr_workforce_authority.py` at 100% statements and
branches. `hr_governed_history.py` is 96.14% statements / 90.00% branches. The
remaining defensive ancestry/coverage alternatives are not hidden or excluded.
EOS aggregate branch margin remains small (94.07%); later work must preserve
the existing floor rather than weaken it. The owner run also includes the new
current-OA revision-change race test.

The first EOS run overlapped source formatting/hardening and therefore mixed
runtime trace line numbers with the changed source. Its 3,760 tests passed, but
the reported branch coverage failed. It is superseded only by the final
fixed-source owner rerun, with no lowered threshold or ignored branch.

## Handoff

The consolidated local receipt is
[`w80-ca00za9h3-closure.json`](../../reports/quality/w80-ca00za9h3-closure.json).
It binds the final source fingerprints, owner coverage, PostgreSQL scope and
explicitly ungranted installed boundaries; it is not a bearer or runtime grant.

H.3 closes only its component, current-contract and actual PostgreSQL boundary.
H.4 can now exercise the same v2 source path with signed installed trust, public
foundation provisioning, actual process restart and numbered Playwright evidence.
The parent A.9 installed acceptance is still `NOT_GRANTED`; Stage B stays `BLOCK`.
No existing day result or closed-month snapshot was changed by history admission.

At H.3 closure only H.1/H.2 were authorized for commit (`ae1da63`), excluding
H.3. The subsequent H.4 task explicitly authorizes validated H.3/H.4 commit for
clean-source packaging, without push; see its separate source/installed record.
No new migration, Compose/OCI build,
Playwright execution, DGX call, Full Gate or parent installed PASS is claimed.
