# W80-CA00Z-A.9H.1 Historical Authority Entry Review

- Date: `2026-12-27`; reconciled `2026-12-28`.
- Source: `05c698f1b2d2b242ba79474450cf84c3b8ee4bc6`.
- Status: `CONTRACT_CLOSED_H2_ADMITTED`.
- Source/temporal regression: `PASS`; `.9H.1` policy/storage closure: `CLOSED`.
- `.9H.2`: `CLOSED_COMPONENT_AND_POSTGRES`; `.9H.3`, `.9H.4`: `NOT_STARTED`.
- Parent A.9 installed acceptance: `NOT_GRANTED`; Stage B: `BLOCK`.

## Scope And Evidence Limit

Execute the first boundary of the
[active amendment](../transition/MyBee_Phase1/NeX_MyBee_W80_CA00Z_A_9H_Historical_Organization_and_Workforce_Authority_Reconciliation_v1.0.md).
Review existing repository inputs, owner source and the recorded installed
G-R4 target journey. This is not an external HR-system or database-wide search.
The original audit identified no supplied historical source file or approved
source-review policy for that journey. That was a source-availability finding,
not a requirement to obtain real company records before product development.
The user's subsequent decision allows synthetic historical input in an isolated
test Tenant. A fixture still cannot supply an approved authority result.

Deliver the non-runtime
[entry decision](../../domains/mybee/config/organization_history/w80_ca00za9h1_historical_authority_entry.v1.json)
and [owner component regression](../../tests/test_nex_eos_mybee_w80_ca00za9h1_history_entry.py).
The decision is neither runtime configuration nor an authority receipt.

## Data-Origin Review

| Origin | What it proves | What it does not prove |
|---|---|---|
| LIVE organization/membership/leadership writers | A typed change recorded at the actual creation/change boundary, in the same transaction as current projection | Earlier business validity does not prove pre-creation organization or roster |
| Current-projection backfill | The last known snapshot from `updated_at`, explicitly partial before that foundation | No reconstruction of earlier parents, status, roster, leadership or employment |
| Installed G provisioning | A new Tenant/company/organization/employee configured through public commands | The runner selects the previous month, but supplies no independent historical source/admission |
| Synthetic historical input | Typed graph, population and bounded period for actual product review in an isolated test Tenant | Input dates, fixture labels or hashes do not certify history or establish real company history |
| Component tests | Algorithm/authority behavior with actual OA/WC/EOS components and controlled inputs | In-process transport, simulated clocks or seeded legacy snapshots are not signed installed history |
| Source documents and review proof | Potentially usable only after source/custodian/policy/identity/coverage validation | A digest, arbitrary approval reference or current administrator label alone certifies nothing |

The G-R4 failure receipt remains a genuine negative result:
`reports/deployment/mybee-w80-ca00za9g-installed-product-entry-r4.json`.
Its previous-month root-not-effective refusal and recorded zero residue are
not relabeled PASS. The existing G script and browser setup are unchanged.

## Frozen Safe Decisions

1. Default to prospective facts from the first proven boundary. Keep business
   validity, history `effective_at`, actual recording/admission time and current
   authorization time distinct. Never backdate recording or reinterpret Y-A.
2. Keep current OA actor/action/revocation checks and current EOS company scope;
   TEAM still requires current leadership. A past leader is not today's reader
   or operator. Service trust is not a human grant.
3. Preserve source-version uniqueness, history hashes/rows, immutable triggers,
   and atomic current-projection/history writes. Repeated LIVE backfill/replay
   must not create predecessor facts or change the original actor.
4. Require bounded proven graph/population/identity intervals. Unknown history
   is not explicit non-employment. LIVE `COMPLETE` labels do not prove an entire
   earlier month, and elapsed-period completeness is independent of coverage.
5. Reject conflicting source intervals or unproven identity continuity. Do not
   select a preferred source, merge by name, infer a split/merge, or silently
   shorten the requested period.
6. Retain strict v1 receipt validation, the 60-second current-authority lifetime
   and source-bound pagination. Any new receipt must be separately admitted.
7. Use fixtures only as input/component data. Installed business mutation must
   use authenticated public AE/owner commands. No installed clock override,
   trigger bypass, forged approval/workforce proof or direct business DB seed.

## Storage-Fit Review

| Existing structure | Reuse assessment |
|---|---|
| Three typed history tables | Reuse current streams, reduction and immutability. Their per-entity source version and constrained origins are not an independent admission namespace |
| `eos_business_operation` / `eos_idempotency` | Reuse owner transaction, replay and command identity. A `result_json` field is not an immutable source authority model |
| `eos_outbox` | Reuse delivery when needed, not as evidence of historical employment or source review |
| `eos_ea_document_revision` / real approval proof | Selected: typed immutable input revision, existing DOCUMENT_SIGNOFF scoped case and actual WC/EOS stage decisions; admission derives from the final persisted binding |
| HR attendance/entitlement stores | Remain consumers and attendance SoRs. Do not duplicate EOS organization history or misuse a leave effect as an organization-admission record |

The reviewed storage decision is reuse, without a new table or migration.
Preserve immutable document revisions and the final case/decision chain; derive
admission identity from Tenant, document/revision/content, definition, case,
policy and every blocking decision. A digest alone is not authority. LIVE
history versions, current projections and their immutable triggers stay intact.
A correction is a new independently reviewed document with an approved
predecessor reference, never a rewrite. Source precedence, competing corrections
and workforce coverage remain `.3` resolver concerns; a second approved source
does not implicitly win.

Relevant owner sources are
[history](../../services/nex-eos/nex_eos/organization_history.py),
[transaction/replay/outbox](../../services/nex-eos/nex_eos/business_transactions.py),
[electronic document revisions](../../services/nex-eos/nex_eos/electronic_approval_documents.py)
and [formal proof](../../services/nex-eos/nex_eos/approval_instances.py).
No new process, queue or organization SoR is needed by either option.

## Authority And Public Contract Review

Ordinary organization/attendance administration and administrator labels do not
implicitly grant historical certification. Freeze these explicit decisions:

1. `ORGANIZATION_HISTORY_CUSTODIAN`: current `tenant:organization-history:manage`,
   `:submit`, `:read`. `ORGANIZATION_HISTORY_REVIEWER`: current
   `tenant:organization-history:admit`, `:read` and existing approval actions.
   Provision these profiles through current OA administration, not fixture grants.
2. Use a current ACTIVE `BUSINESS_FORMAL` document-signoff policy with at least
   one APPROVAL stage and `REQUESTER_EXCLUDED` at every blocking stage. All
   reviewers need current history-admit authority and same-company identity;
   APPROVAL also requires current EOS leadership matching its stage role.
3. Allow `CUSTODIAN_LEDGER` / `ORGANIZATION_CHANGE_RECORD` with attestation,
   source/record references, stable IDs and bounded half-open UTC intervals.
   Reject future intervals, name-only mappings and caller approval/receipt fields.
4. Use `/api/v1/organization/history-admissions` and signed AE-to-EOS owner
   handlers, identified as `ORGANIZATION.HISTORY_ADMISSION.<ACTION>`. Reuse
   existing electronic-document preview/submit and actual WC human decisions.
5. Only final APPROVED, independently decided, hash-consistent persisted state
   yields admission. DRAFT, partial approval and REJECTED yield none.
6. Admission is not an HR workforce receipt or a bearer grant. Existing strict
   v1 workforce validation and current-authority lifetime remain unchanged.

## Original Source Audit Verification (2026-12-27)

- New focused temporal/current-authority tests: **9 passed**.
- Expanded regression across 12 files: **220 passed**, no skips. Includes Y-A
  history/writers/backfill/resolver/current-leadership, Y-B scope, EOS workforce,
  HR authority consumer, G product commands and AE entry. This is component
  evidence, not an installed or Full Gate result.
- Reused Y-A source/writer audit: **PASS**, seven writers, zero issues. Dynamic
  inventory: EOS `2582_eos_hr_effect_delivery`, OA
  `2561_oa_service_principal_hr`. These are observed heads, not new migrations
  or hard-coded future assertions.
- Ruff format/check: **PASS** for the new test file.
- Exact-once full test-ownership inventory: **PASS**, 2115 files, zero missing
  or duplicate assignments. The new top-level `test_nex_eos_*` file belongs to
  the ordinary EOS owner lane without a manifest/classification change.
- Existing Starlette/httpx deprecation warning remains non-blocking.

Local generated evidence:
`reports/quality/w80-ca00za9h1-focused.xml`,
`reports/quality/w80-ca00za9h1-regression.xml`, and
`reports/quality/w80-ca00za9h1-existing-history-source-audit.json`.
Ownership evidence: `reports/quality/parallel/w80-ca00za9h1-inventory.json`.
Unit tests use isolated in-memory stores; no installed history, clock or
authorization is replaced. PostgreSQL/Compose/OCI, DGX, Full Gate and new
Playwright screenshots have not been run. HR production code and the existing
98%/96% HR and 96%/94% repository coverage floors are unchanged; no new coverage
measurement is claimed.

## Reconciled Entry Decision

`.9H.1` is closed by the review/storage decisions above. `.9H.2` may implement
governed admission using synthetic input, public AE commands and actual review.
Real company legacy records are not a development entry prerequisite. Keep the
G-R4 negative receipt and do not insert backdated LIVE facts.

The 220-test result above remains evidence of the original audit, not a new
implementation result. See the separate
[H.2 implementation record](mybee_phase1_w80_ca00za9h2_governed_history_admission.md)
for APIs, new tests and PostgreSQL/installed limits. Proceed `.2 -> .3 -> .4`
one at a time. H.2 alone cannot activate HR historical workforce consumption,
close parent A.9 or grant Stage B. No commit/push is included.
