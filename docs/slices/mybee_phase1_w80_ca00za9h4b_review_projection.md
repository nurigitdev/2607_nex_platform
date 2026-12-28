# W80-CA00Z-A.9H.4B Electronic Document Review Projection Closure

- Status: `CLOSED_WITH_H4_R12_AND_FULL_R5`.
- H.4A source/component and installed preview/submit pass at `de97ca34`.
- R5 proves a real WC PENDING item exists, but the generic document-signoff
  display reader only loads financial contexts. Electronic document detail
  therefore returns 404 and the inbox falls back to a generic title.
- No push; parent A.9 acceptance remains `NOT_GRANTED`, Stage B `BLOCK`.

Latest H.4 R12 and fresh Full R5 at `b7ff5c45` PASS the real protected review,
independent decisions and later installed sequence. See the
[H.4 closure](mybee_phase1_w80_ca00za9h4_installed_reentry.md); previous dated
failures remain history. No component test is relabeled as installed proof.

## Boundary

Reuse the existing protected review-display route and AE/WC authorization,
electronic document repository, immutable submitted revision and versioned
definition. Share the finalizer's case/subject/hash validation with the reader.
Preserve financial context behavior and never create a financial context,
ApprovedDocument, amount or work code for a non-financial document.

The non-financial review has no `approved_document_id`; the nullable field is
not approval authority. Case, submitted revision, definition/template digest,
subject hash and deterministic projection hash provide the binding. Render
typed template fields as readable text rather than a raw JSON blob. Reject
oversized or inconsistent content rather than silently truncate it.

Existing minimal immutable attachment manifests remain authoritative. Any
attachment identifiers in this read model are deterministic presentation
references, not newly minted stored evidence or grants. Reuse the existing
gate-scoped download route and storage gateway; never expose object references
to the browser or add an unguarded download route.

No new table/migration, queue, process or provider is needed. Existing immutable
locks and source-bound failure evidence remain preserved.

## Gates

1. Public component submit/read projection and real OA/WC/EOS checks; current
   permission removal, owner/tenant isolation, immutable replay and hash drift.
2. Financial review/finalization and H.1-H.4A regressions remain intact.
3. Validated-source commit, exact-source OCI/Compose and H.4 re-run with real
   independent review, worker delivery, HR close/restart/retirement and cleanup.
4. Then the authorized two-lane `ca00i7` Full Gate. Stop on any new structural
   product gap; do not approve a generic item without its source content.

## Source Verification

- Existing revision hash bytes/domains are unchanged. A shared pure helper is
  reused by the writer and review reader to recompute payload/manifest/content
  hashes; review also validates the immutable definition/template digest.
- Protected review and finalization share the existing case/subject binding
  validator. Financial-context behavior remains intact.
- Real in-process OA/WC/EOS and public AE review, current permission removal,
  cross-Tenant denial, immutable replay, eight storage-corruption variants,
  readable nested input and gate-scoped attachment references are exercised.
  Corruption injection is confined to disposable SQLite negative tests, not
  installed authority creation or public acceptance.
- Final expanded focused regression: **209 passed, 1 existing PostgreSQL
  opt-in skip**, `reports/quality/w80-ca00za9h4b-final-focused.xml`. This includes
  ordinary `GENERAL.MEMO.PROPOSE` variants, not only historical source input.
- EOS owner lane: **3,933 passed, 91 existing opt-in skips**, 511.947 seconds;
  `reports/quality/parallel/w80-ca00za9h4b-eos-entry-r1/`. This is a test-lane
  precheck, not a complete Checkpoint/Full Gate or standalone coverage-floor
  acceptance. Its partial EOS-prefix coverage is 96.3112% statement/93.05%
  branch; three ordinary EOS Slice-profile cross-owner tests execute in other
  canonical lanes. Do not combine supplemental runs into this report or lower
  thresholds. Fresh Full Gate must validate its admitted complete lane set.
- Final ownership inventory: **2,126 files**, resolved missing/duplicate zero;
  existing ownership rules and immutable locks remain unchanged.
- Ruff/whitespace checks pass. Clean-source packaging, installed re-entry and
  Full Gate are pending; no installed/parent PASS is inferred from source gates.

## Installed R6

- Clean source `7398906c00825597450f4286f1156a523b939b9d` passes ten-image and
  composed AE packaging and signed startup. Actual EOS review-display and AE
  user-projection now return 200 with the exact source title and readable
  1,103-character content. Five numbered screenshots and private diagnostics
  are preserved in the R6 installed receipt/evidence directory.
- The runner incorrectly required the raw WC inbox card to contain the source
  title. That bounded list uses an existing generic title; detail uses the
  separate owner projection. Do not alter WC publication identity or infer
  financial context simply to satisfy a title selector.
- Select the real PENDING decision item by the public submission receipt's
  exact EOS case reference, rejecting ambiguous matches and reference-only
  participation. Verify the fresh public projection's gate/case/title and
  visible full content before any browser decision. A pure selector regression
  covers duplicate titles, wrong case, terminal/reference items and ambiguity.
- Selector/runner regression: 28 passed; no network mock or title-based
  authority assumption is used in installed selection.
- Cleanup passes: nine schemas removed; Docker containers/networks/volumes
  zero; public data/index/trigger/migration snapshots unchanged.

Raw WC inbox title enrichment for non-financial electronic documents remains a
separate usability follow-up. H.4B does not claim to change that list contract
or introduce unbounded per-item owner queries. Full source details must remain
available through the protected owner projection in the meantime.

## Installed R7

- Clean source `7f102ea7ac56695fcaacad109d0fa382ceaae1c4` passes OCI/AE
  packaging, signed Compose, case-bound browser selection, visible source
  title/full content, independent approval and decision replay.
- The existing WC event-delivery worker delivers the real decision; EOS reaches
  APPROVED and issues the v2 historical roster receipt with the original
  approved source admission. No internal event delivery or authority injection
  is used. Screens `006_` and `007_` prove review and approved source.
- The next G setup command fails at work-schedule assignment with HTTP 403,
  `HR_SETUP_EMPLOYEE_DENIED`. Its current-day workforce reply contains the
  correct single employee but `history_complete=false`; the newly created
  native membership only covers the current observation interval. The current
  setup consumer incorrectly requires whole-day history completeness.
- Do not remove completeness checks indiscriminately or substitute the past
  source as present authority. A separate H.4C current-point-versus-period
  authority decision is proposed before changing HR setup behavior.
- Preserve `reports/deployment/mybee-w80-ca00za9h4-installed-history-r7.json`,
  seven numbered screenshots and restricted DEBUG evidence. Nine schemas,
  containers, networks and volumes are removed; public inventory is unchanged.
- Full Gate remains deferred at the new structural blocker. H.4A/H.4B success
  does not grant HR day/month/restart, G re-entry or parent A.9 acceptance.

## Separate Source Regression Decision

The user authorized Repository Full Gate. A separate H.4A/H.4B source run began
at `2f4bdc5e`, then was interrupted (exit 130) when the user approved H.4C,
before its source changed. Preserve the interrupted receipt and partial files,
but do not reuse their coverage or claim PASS. After H.4C, run a fresh canonical
two-lane `ca00i7` gate with 300-second warm-up, 96%/94% aggregate floors and HR
98%/96% verification. Do not combine the owner precheck or interpret source
regression as installed/parent closure.
