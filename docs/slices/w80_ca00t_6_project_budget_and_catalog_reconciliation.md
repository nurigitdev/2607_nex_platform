# W80-CA00T.6: Project Budget and Catalog Document Reconciliation

## Status

COMPLETE

## Product Boundary

- Project application approval keeps one composite case. The organization
  committee stage is admitted as `APPROVAL`, while the positive initial-budget
  finance stage is admitted as `CONSENT` with an authority-role binding.
- The existing Project/Budget finalizer remains the only activation boundary.
  It atomically activates the approved Project and its initial budget from the
  same terminal case; no second approval case or budget-only approval is
  introduced.
- Ordinary BusinessProposal approval remains organization-ladder approval
  only. Supplying a consent stage to its approval-only selection contract is
  rejected instead of being silently reclassified.
- Electronic approval catalog policies can compose organization approval and
  functional consent. Approval stages require an admitted principal; consent
  stages remain authority-role pools and are claimed by a freshly authorized
  human participant.
- The leave/HR example is expressed entirely by catalog policy data: an
  organization approval stage followed by an `hr_approver` consent stage.
  No document type, Tenant, subject, Project, amount, or candidate is embedded
  in product code.
- Scoped approval persistence, WC work-item routing, document-signoff
  decisions, OA authorization, and replay identities are reused. This Slice
  adds no migration, queue, table, or scenario-specific runtime path.

## Compatibility

- Historical approval-only policies remain valid and readable.
- Approval-line nominations are required only for `APPROVAL` stages. A
  `CONSENT` stage is resolved through its authority role and therefore cannot
  be forged as an organization position or a requester nomination.
- Sequential signoff resolves the actual current policy stage before every
  decision. Organization approval checks leadership authority, whereas
  consent checks the required effective OA role.
- Rejection remains terminal for the submitted case. Resubmission continues to
  require a new document/application revision and a newly frozen line hash.

## Verification

- Focused EOS regression: `279 passed`, `3 skipped`.
- EOS Slice Gate: PASS, `171` owned tests.
- Statement coverage: `96.78%`.
- Branch coverage: `94.82%`.
- Contract validation: PASS (`285` schemas, `324` examples, `261` negative
  examples, `10` OpenAPI documents).
- Golden Journey transition audit: PASS.
- Demo/product dependency audit: PASS.
- Gate evidence:
  `reports/quality/w80-ca00t6-eos-slice-gate.json` and
  `reports/quality/slice-latest.json`.

## Next Boundary

W80-CA00T.7 must prove these generic policy compositions on actual PostgreSQL
and authenticated Playwright surfaces, including direct and role-pool consent,
rejection and resubmission, revocation, cross-Tenant denial, restart, replay,
and numbered screen evidence.
