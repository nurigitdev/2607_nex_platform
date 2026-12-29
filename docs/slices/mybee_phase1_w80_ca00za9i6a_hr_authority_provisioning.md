# W80-CA00Z-A.9I.6A HR Document Requester and Consent Authority Provisioning Closure

- Date: `2026-12-30`.
- Status: `CLOSED_PROTECTED_AUTHORITY_COMPONENT_I6_RESUME_ELIGIBLE`;
  I.6/parent A.9 `NOT_GRANTED`, Stage B `BLOCK`.
- Entry baseline: `a3396cd8`; retain the preceding I.6 blocked-entry evidence.

## Reviewed Scope

Reuse OA user provisioning, Role/Group assignment, effective authorization,
candidate resolution and session revocation. Do not add a table, migration,
queue, process, browser-authored authority or installation business-authority seed.

| Duty | Explicit grant | Does not grant |
|---|---|---|
| `HR_DOCUMENT_REQUESTER` | Existing ordinary scopes, self-attendance read and canonical `hr:document:submit` | Approval/consent, cancellation, retry, catalog, entitlement or administrator authority |
| `HR_CONSENT_APPROVER` | Existing ordinary scopes, `hr_approver`, `approval:read`, `approval:decide`, `approval:consent` | Request/cancel/retry, catalog/entitlement, finance approval or administrator authority |
| Cancellation employee/operator | Existing profiles unchanged | No implicit expansion into original-document requests or HR consent |
| Tenant Role/Group composition | Exact reviewed set: `hr:document:submit`, `hr:attendance:self:read`, `hr:leave:cancel`, `hr:leave-cancellation:retry`, `approval:read`, `approval:decide`, `approval:consent` | Arbitrary `hr:*`, service/platform/admin actions, entitlement ISSUE/ADJUST, catalog or schedule writers |

Profiles initialize a newly created account only. Existing accounts gain or lose
duties through audited Role/Group commands, not profile replacement or direct
membership mutation. Role labels alone do not grant actions. Effective current
OA role plus action, company/employee boundaries and requester-excluded SoD
remain required by EOS/WC. No unrelated historical-reviewer profile is borrowed.

## Contract And Verification Boundary

Expose both profiles in the existing OA user-create enum and Web selector while
keeping ORDINARY_USER as the default. Publish a new immutable compatibility
snapshot/admission and paired activation/rollback bindings for the exact OA enum
and explicit delegation policy delta. Old I.4 bytes and signed service grants,
EOS/HR APIs, NSL packages and READ capability release identities remain unchanged.
Historical verification must use its pinned source contract, not reinterpret an
old snapshot as admitting the new enum. Active validation remains exact.

Verify public AE forwarding/current OA provisioning with actual isolated
PostgreSQL, profile and Role/Group composition, candidate discovery, login-scope
subset checks, session invalidation on grant changes/revocation, SoD, replay,
cross-tenant and zero residue. Retain the strict HR Gate floors of 98% statement
and 96% branch; no new exclusions or merged supplemental coverage. This Slice
does not claim installed OCI/browser acceptance or close parent A.9. Resume I.6
only after this authority boundary and its additive admission pass.

## Implemented Source Boundary

- OA `human_authority_profiles.py` defines the two opt-in duties; the existing
  user-create command persists them using the same membership/credential stores.
  The Tenant Web user-create selector exposes both. Default ORDINARY_USER and
  every preceding profile are unchanged.
- `tenant_authorization_administration.py` admits only the seven reviewed
  actions above. Existing current-Tenant administrator checks, scope validation,
  audited Role/Group commands and atomic session invalidation are reused.
  Creating a Role does not grant it to an account. Existing accounts receive
  explicit Group/Role assignments; consent and recovery remain separate duties.
- Actual PostgreSQL exposed an existing identity lookup defect:
  `authorization_repository._select_record()` lowercased Tenant/subject IDs,
  although inserts preserved them. An uppercase Tenant/employee could not revoke
  an existing assignment using its correct revision. Both memory and SQL now
  reuse the same key normalization: only Role/Group identifiers are lowercased;
  Tenant/subject identities retain their exact case. No data rewrite, identity
  alias, optimistic-revision bypass or migration is introduced. Case-distinct
  Tenant/subject unit vectors, stale revision refusal and uppercase PostgreSQL
  session/revocation vectors protect this correction.
- Additive compatibility snapshot
  `domains/mybee/compatibility/platform.ca00za9i6a.v1.lock.json`, human-authority
  admission, and paired activation/rollback locks bind exactly two OA enum
  additions and the human delegation policy. The active compatibility alias
  advances; all old immutable artifacts remain byte-identical. Previous I.4
  validation reconstructs its pinned contract from Git, validates the exact
  current successor separately and cannot roll the active alias backward.
  Lock-only rollback against the new OA contract is rejected; explicit duty
  revocation and session invalidation precede a matching application rollback.
- Shared OCI context inventory and the canonical AE image staging path include
  all four new immutable artifacts. A real temporary staging test verifies
  byte-identical copies. Its wheel-shaped file is packaging input only, never
  admitted or executed. No actual image build or runtime activation is claimed.
  EOS/HR/AE APIs, signed service-grant policy, NSL artifacts and READ release
  identities remain unchanged.

## Protected Verification Matrix

| Boundary | Actual proof |
|---|---|
| Public provisioning | Public AE administration facade forwards over loopback HTTPS to actual OA routes, signed service credentials/key repository and current SQL authority; creates both new and existing cancellation profiles |
| No implicit authority | Fresh Tenant Admin/ordinary user gain no HR duty; unassigned Role grants no consent; unknown HR prefix/admin/service actions are rejected without authorization mutation |
| Existing-account composition | Explicit Role, Group, Group-Role and membership commands combine original request/cancel duties and keep HR consent/recovery separate |
| Effective login | Real OA password login computes current SQL authorization; subset scopes succeed, requested consent outside requester authority is refused |
| Session invalidation | Grant/revocation and account suspension revoke old sessions; re-grant does not revive an old session; new login reflects current duties only |
| Current OA and SoD | Actual WC repository/atomic claim rejects requester self-claim; concurrent exact claim produces one row; revoked consent rejects a subsequent decision |
| Replay/restart | Public create replay returns the same business receipt; changed replay returns 409; envelope request/trace IDs are contextual, not replay identity; engine reconnection preserves candidates and a decision replays exactly |
| Isolation | Cross-Tenant AE mutation returns 403; actual uppercase Tenant/employee IDs remain exact during updates; all nine public inventories/row digests/schema lists match and isolated schemas are removed |
| Immutable admission | Exact old bytes, two-value OA schema delta, successor checks, write-once artifacts, drift rejection, rollback mismatch and both package context paths |

The WC work-item used for claim/SoD is a component command input. It does not
stand in for a publicly approved EOS document or authorize an HR effect. Browser
identity tokens and initial installation-root/credential bootstrap in these
tests are explicitly component setup. Signed inter-service TLS and actual OA
password/session checks do not make this an installed Compose/browser-PKI proof.
No direct SQL business-authority mutation is used; migrations and teardown are
isolated operational setup. I.6 must exercise the full public approval/effect
path with installed sessions and numbered Playwright/DEBUG evidence.

## Verification Ledger

Keep separate attempts and do not merge supplemental coverage into owner Gates.

- Initial focused r1: one historical-fixture setup failure; r2: 32 PASS.
  The old fixture now copies the admitted successor files before checking drift;
  no admission check is disabled.
- PostgreSQL r1-r2: required introspection/signing-custody/publication policy
  rejected incomplete test setup. Use real SQL principal, credential, key and
  introspection services; keep SIGNED_ONLY and existing minimum key policy.
- PostgreSQL r3: replay assertion incorrectly included per-call request/trace
  IDs. Compare business receipts only; require those envelope fields to exist.
- PostgreSQL r4-r5: correct expected revision still failed for the uppercase
  Tenant. These receipts identify the real case-normalization defect above;
  fixing test expectations alone was insufficient.
- `reports/quality/w80-ca00za9i6a-postgres-r6.xml`: 2 PASS, no skips.
  Corresponding `.db.json` records unchanged nine-owner public inventories,
  row/schema hashes and zero residue. The same two tests run again through the
  ordinary OA owner namespace with the explicit PostgreSQL flag enabled.
- `reports/quality/w80-ca00za9i6a-nex-oa-r1.gate.json`: 5/5 PASS;
  1,484 tests passed, 19 existing opt-in skips. Statement 96.856884%, branch
  94.818304%, above this run's 96%/94% floors. New protected cases are not skipped.
  Contracts: 313 schemas / 325 examples / 262 negative examples / 11 OpenAPIs;
  transition and product-dependency audits: zero findings.
- `reports/quality/w80-ca00za9i6a-case-keys-r1.xml`: 42 PASS;
  `w80-ca00za9i6a-regression-r1.xml`: 85 PASS;
  `w80-ca00za9i6a-packaging-r2.xml`: 30 PASS, including all 12 new admission/
  staging checks. These overlapping runs are not added together as distinct tests.
- `reports/quality/w80-ca00za9i6a-web-r1.json`: 11 React tests PASS, including
  both explicit profile submissions and unchanged ORDINARY_USER default.
  `w80-ca00za9i6a-local-r1.json`: admission, Ruff lint/new-file formatting,
  TypeScript and production build all exit 0. Existing Starlette/httpx and
  frontend bundle/directive warnings are non-blocking and not suppressed.

- `reports/quality/w80-ca00za9i6a-nex-hr-r1.gate.json`: 5/5 PASS;
  867 tests passed, no skips. Statement **99.483440%**, branch **98.387097%**,
  retaining 98%/96% floors. Source totals (3,291 statements / 992 branches) and
  122 excluded lines equal I.5; no new exclusions or supplemental coverage
  merging. The existing I.1-I.5 actual PostgreSQL matrix runs within this Gate.
  Contracts and transition/product-dependency audits also pass unchanged.
- OA/HR Gate `.db.json` receipts independently retain the nine-owner unchanged
  public inventory/row/schema observations and zero residue.
- `reports/quality/w80-ca00za9i6a-closure-r1.json` derives completion from JUnit,
  owner Gates, separate statement/branch fields, React/local results and DB
  observations. It binds changed source and report/log bytes, verifies every
  previous immutable artifact against `a3396cd8` (except the deliberately
  promoted mutable alias), and records the uncommitted worktree honestly.

I.6A closes the human-authority entry blocker. I.6 is eligible to resume its own
installed acceptance, not already PASS. Parent A.9 remains open and Stage B
BLOCK. No new OCI/Compose/Playwright, Repository Full Gate, commit or push is
performed by this corrective Slice.

## Reproduction And Next Boundary

Use the existing private test-identity resolver and isolated-schema helpers;
never put connection credentials into committed commands or use development
databases. Enable `NEX_MYBEE_W80_CA00ZA9I6A_POSTGRES=1` for the new protected OA
module. Preserve the I.5 flags for the strict HR owner run, unique coverage/log
paths and the unchanged 98%/96% floors. Do not overlap owner Gate writers to
`slice-latest.json`; preserve a separate per-owner copy immediately.

```bash
.venv/bin/python scripts/quality/build_mybee_w80_ca00za9i6a_compatibility.py
.venv/bin/python -m pytest -q tests/test_nex_oa_mybee_w80_ca00za9i6a_postgres.py
.venv/bin/python scripts/quality/run_tiered_quality_gate.py slice \
  --service nex-hr --statement-min 98 --branch-min 96 \
  --report-path reports/quality/w80-ca00za9i6a-nex-hr-r1.coverage.json
```

The PostgreSQL command requires the explicit opt-in and existing private
environment above; a skipped invocation is not protected acceptance. For a
fresh rerun, use new report names rather than overwrite these receipts.
Next is parent I.6's installed public provisioning/approval/effect journey,
not another authority fixture, Stage B or a blanket parent closure.
