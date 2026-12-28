# W80-CA00Z-A.9H.4A Requester-Scoped Candidate Authority Closure

- Status: `CLOSED_WITH_H4_R12_AND_FULL_R5`.
- H.4's installed boundary is closed; parent A.9 remains `NOT_GRANTED`, Stage B `BLOCK`.
- Validated-source commit, clean-source OCI/Compose and Full Gate are approved.
  No push is authorized.

Latest verification: H.4 R12 and fresh Full R5 at `b7ff5c45` PASS. See the
[H.4 closure](mybee_phase1_w80_ca00za9h4_installed_reentry.md); earlier failures
below remain source-bound history, not current blockers. No parent grant.

## Minimal Product Change

Forward the document owner's existing `requester_subject_id` from the generic
electronic approval workflow to `EosOrganizationApprovalAuthoritySource`.
The source must resolve the requester's current organization ancestry and
current OA candidate authority. Do not use historical leadership, a global
reviewer, fixture authority or a tenant default. Existing history-specific
reviewer filtering and requester-excluded SoD remain unchanged.

No API field, DB migration/table, queue, process, admission lock or runtime
policy change is required. Existing immutable evidence remains untouched.

## Verification

1. Real organization repository/resolver plus current OA service regression:
   distinct requesters and team/part ancestry, missing requester, self approval,
   cross-Tenant isolation and fresh OA permission removal.
2. Public history document preview through the actual component composition;
   rejected previews cannot mutate DRAFT/revision state. Component transport
   is not signed installed proof.
3. Existing non-history electronic approval and H.1-H.4 regression.
4. Validated-source commit, new exact-source OCI images, H.4 public/signed
   independent WC approval, day/month/restart/retirement/cleanup acceptance.
5. Then the unchanged two-lane `ca00i7` Full Gate with 300-second warm-up.

Stop and record any additional structural product gap rather than broaden
this correction or weaken installed acceptance.

## Source Gate

- Product change is one forwarded keyword argument; no schema/contract/lock
  change. Ruff and whitespace checks pass.
- Focused ordinary electronic approval, H.2/H.3 history and H.4 harness
  regression: **144 passed**, `reports/quality/w80-ca00za9h4a-focused-r2.xml`.
- Full ownership inventory: **2,125 files**, resolved missing/duplicate zero;
  the new test is selected by the existing NeX-EOS namespace without a new
  exclusion or ownership override.
- Clean-source packaging, installed re-run and Full Gate are pending. These
  source/component results grant no installed or parent acceptance.

## Installed R5

- Clean source `de97ca34ca11510aa529b7829636957b38505643` passes ten-image
  OCI and composed AE runtime packaging and signed Compose startup.
- Actual public history preview now resolves the selected independent reviewer
  and explicit submit succeeds. A real WC PENDING work item is published.
- R5 then exposes a separate existing read-model gap: the electronic case has
  no financial signoff context, and the old review-display reader returns 404.
  The browser cannot obtain source title/content through user projection.
  Do not treat it as missing WC delivery or approve a generic item blindly.
- [H.4B](mybee_phase1_w80_ca00za9h4b_review_projection.md) is explicitly
  approved to close that generic immutable electronic document projection.
- R5 receipt: `reports/deployment/mybee-w80-ca00za9h4-installed-history-r5.json`;
  five numbered screenshots and private DEBUG evidence remain preserved.
  All nine generated schemas and Docker resources are removed, with unchanged
  public inventory. No new installed/Full Gate/parent PASS or push is claimed.
