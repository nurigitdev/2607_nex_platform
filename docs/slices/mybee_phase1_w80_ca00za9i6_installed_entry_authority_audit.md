# W80-CA00Z-A.9I.6 Installed Entry Authority Audit

- Date: `2026-12-29`.
- Status: `ENTRY_BLOCKED_HUMAN_HR_AUTHORITY_PROVISIONING`.
- Source baseline: `a3396cd8`; I.1-I.5 remain CLOSED at their recorded boundaries.
- I.6 installed acceptance: `NOT_GRANTED`; parent A.9: `NOT_GRANTED`; Stage B: `BLOCK`.
- No product code, migration, lock, service grant or human authorization policy
  is changed by this audit. No commit or push is performed.

## Existing Composition To Reuse

The [H.4 installed runner](../../scripts/deployment/run_mybee_w80_ca00za9h4_installed_history.py)
already composes canonical images, nine isolated test databases, actual OA
sessions, managed signed service trust, independent WC/EOS review, workers,
historical workforce admission, daily/monthly attendance, restart and cleanup.
Its [browser runner](../../apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9h4History.mjs)
retains numbered screenshots and actual public-AE calls without network mocks.
The G setup phases and DEBUG collector are reusable; do not introduce another
deployment, queue, authority seed or alternate business path for cancellation.

I.5 already proves the compensation kernel, concurrency, abrupt process loss,
bounded redrive and current-authority refusals. Reuse that protected evidence;
I.6 must additionally prove public provisioning and actual installed sessions.
An owner fixture with manually supplied HR membership scopes is not that proof.

## Source-Backed Entry Gap

| Boundary | Current contract and consequence |
|---|---|
| [EOS public HR catalog publisher](../../services/nex-eos/nex_eos/hr_product_commands.py) | Publishes original HR definitions with `oa_action="hr:document:submit"`. This is the action subsequently passed as the requester action into the scoped-approval case. |
| [Electronic workflow](../../services/nex-eos/nex_eos/electronic_approval_workflow.py) | Uses the frozen definition's requester action, current organization and OA/SoD checks. Do not substitute a weaker action to make the journey pass. |
| [Human authority profiles](../../services/nex-oa/nex_oa/human_authority_profiles.py) | No admitted user-create profile grants `hr:document:submit`. Cancellation EMPLOYEE and OPERATOR grant their separate cancel/retry actions; ATTENDANCE_ADMINISTRATOR grants setup/catalog/entitlement actions, not HR document submission. |
| HR consent provision | No admitted profile combines the `hr_approver` role with `approval:consent`. ORGANIZATION_HISTORY_REVIEWER has consent authority for its declared purpose, but is not an HR approver profile. Reusing that unrelated profile just to construct a passing fixture is not a reviewed HR provisioning contract. |
| [Tenant Role administration](../../services/nex-oa/nex_oa/tenant_authorization_administration.py) | Fresh-tenant delegable actions are the declared default product, Project and bounded Tenant-read sets. New `hr:document:submit`, `approval:consent`, cancel and retry role scopes are not in those sets and are refused. A role label by itself is not an action grant. |
| Existing storage and trust | Current membership/Role/Group/session and signed AE/EOS/HR paths can be reused. This is a human provisioning/admission gap, not evidence that the ledger, dispatcher or cancellation handler must be reimplemented. |

The distinction matters for a newly provisioned Tenant. Existing component
fixtures explicitly create memberships with the original submit and HR-consent
actions through owner repositories. That is valid for their component scope,
but cannot be carried into installed acceptance as a hidden business-authority
bootstrap. Only the already admitted installation root bootstrap is reused.

## Actual PostgreSQL Entry Probe

`reports/quality/w80-ca00za9i6-entry-r1.json` records the negative owner-command
probe at this source. It is **not** a public AE/browser/Compose PASS.

1. The existing isolated OA schema helper verifies the dedicated
   `nex_oa_test` / `nex_oa_user` identity, replays the current migration inventory
   and asserts schema removal on exit.
2. Existing installation-root and Tenant-provisioning commands create the
   initial Tenant Admin. Existing user-create commands successfully provision
   five supported profiles: cancellation employee, cancellation operator,
   attendance administrator, business approver and historical reviewer.
3. A supported `finance:document:read` Role control succeeds through the actual
   Tenant authorization service, distinguishing an HR-policy refusal from an
   unavailable database, broken admin identity or disabled generic Role API.
4. Separate Role-upsert commands for `hr:document:submit`, `approval:consent`,
   `hr:leave:cancel` and `hr:leave-cancellation:retry` each return the typed
   `403 oa.tenant_authorization_forbidden` refusal. The authorization snapshot
   before and after those failed commands is identical.
5. The isolated OA schema is removed. All nine public inventories (row counts,
   indexes, triggers and migrations) match before/after. No public schema or
   business row is mutated, and no HR authority/receipt is injected by SQL.

The receipt binds the seven relevant product-source hashes and records profile
results and typed refusals without passwords, DSNs, tokens or raw business
documents. Local probe setup/import and datetime serialization errors were
corrected before publishing the successful diagnostic receipt; they are not
product approval failures or installed execution attempts.

`reports/quality/w80-ca00za9i6-entry-regression-r1.xml` additionally passes 54
existing authorization-administration, human-profile, cancellation-catalog,
H.4 orchestration and immutable I.4 admission tests, without skips. These are
focused regressions, not substitutes for installed trust/session acceptance or
a Repository Full Gate. Existing non-blocking Starlette/httpx warning remains.

## Required Corrective Boundary

Recommended next Slice:
`W80-CA00Z-A.9I.6A: HR Document Requester and Consent Authority Provisioning Closure`.

Decide the narrow human authority contract before granting anything:

1. Provide an explicit, opt-in HR document requester path for the canonical
   `hr:document:submit` action and a distinct independent HR consent path for
   `hr_approver` / `approval:consent`. Retain requester-excluded SoD and current
   OA checks; do not infer either action from Tenant/Platform Admin titles.
2. Reconcile reviewed profile creation and existing Role/Group composition so
   one existing user can be explicitly assigned original-request, cancellation
   or recovery duties without recreating the account or borrowing unrelated
   business profiles. Do not allow arbitrary HR, administrative or service scopes.
3. Keep catalog management, entitlement ISSUE/ADJUST, request, organizational
   decision, HR consent and operational retry separate. No grant to all existing
   accounts, unbounded prefix allowlist, automatic profile migration or scope
   injection into a browser session.
4. Reuse existing OA persistence and session revocation. Review exact public
   enums/AE/Web profile choices and publish additive immutable compatibility/
   activation/rollback artifacts only where their actual contract hashes change.
   Preserve historical bytes and the existing strict admission checks.
5. Verify fresh Tenant provisioning, normal and denied Role assignments,
   current OA/session authority, SoD, replay and revocation against actual
   PostgreSQL. No new table, queue or process is justified by this finding.
6. Resume I.6 with the existing installed journey: current-source OCI/Compose,
   original leave plus independent cancellation approval/HR consent, actual
   effect and explicit recovery/restart, numbered Playwright/DEBUG evidence,
   then canonical two-lane Repository Full Gate and parent matrix reconciliation.

## Acceptance Not Claimed

The successful diagnostic probe confirms the blocker, not a successful business
journey. No new image build, installed browser attempt, screenshot, full HR
approval-to-effect run or Repository Full Gate is claimed at this entry boundary.
No DGX is required or contacted. I.5's HR 98%/96% and protected receipts remain
unchanged; they are not relabelled as an I.6 installed PASS. Parent A.9 and Stage B
remain blocked pending their own acceptance evidence.

## Subsequent I.6A Correction

Preserve this dated failed-entry finding and its original receipts. The
[I.6A corrective record](mybee_phase1_w80_ca00za9i6a_hr_authority_provisioning.md)
now closes human provisioning through explicit HR requester/consent profiles,
bounded Role/Group delegation, current OA/session/SoD and additive immutable
admission. Actual public-AE/signed-OA HTTPS/PostgreSQL, OA owner Gate, strict
HR 98%/96% Gate and packaging/Web checks pass with nine-database zero residue.
This makes I.6 eligible to resume its installed journey; it does not turn this
audit into an installed PASS or close parent A.9/Stage B.
