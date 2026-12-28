# W80-CA00Z-A.9H.4A Requester-Scoped Candidate Authority Closure

- Status: `IN_PROGRESS`; explicitly approved after H.4 installed attempt R4.
- H.4/parent A.9 installed acceptance: `NOT_GRANTED`; Stage B: `BLOCK`.
- Validated-source commit, clean-source OCI/Compose and Full Gate are approved.
  No push is authorized.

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
