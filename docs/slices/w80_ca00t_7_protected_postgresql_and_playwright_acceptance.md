# W80-CA00T.7: Protected PostgreSQL and Playwright Acceptance

## Status

COMPLETE

## Protected Boundary

- The acceptance reuses the W80-CA00T.1 through `.6` product repositories,
  WC claim service, AE facade, and Web surfaces. It adds no product table,
  queue, authority bypass, Tenant branch, or scenario-specific runtime path.
- Actual EOS, WC, and OA test databases are identity-checked and must contain
  the exact repository migration inventory before the protected smoke runs.
- The existing PostgreSQL routing smoke proves immutable line persistence,
  non-blocking reference delivery, exact replay, restart restoration, and an
  atomic role-pool claim with one winner under concurrent attempts.
- Focused regression covers zero-to-four organization approvals,
  zero-to-five functional consents, zero-to-five references, direct and
  role-pool authority, revocation, cross-Tenant denial, rejection, correction
  revision, resubmission, and legacy approval-only compatibility.
- Authenticated Playwright uses the public AE contracts and product UI. The
  browser owns no Tenant, authority, approval, or protected storage identity.
  Remote embedding, reranking, and generation providers are not used.

## Actual PostgreSQL Evidence

| Service | Database / user | Migration head | Residue |
|---|---|---|---|
| NeX-EOS | `nex_eos_test` / `nex_eos_user` | `2576_eos_direct_consent_authority_role` | none |
| NeX-WC | `nex_wc_test` / `nex_wc_user` | `1009_wc_reference_participation_routing` | none |
| NeX-OA | `nex_oa_test` / `nex_oa_user` | `2560_oa_administrative_session_authority` | none |

- CA00T focused regression: `332 passed`, `3 skipped`.
- Actual PostgreSQL policy/delivery/claim smoke: `1 passed`.
- The three skips belong to separately protected S8B/J6 database profiles;
  they are not failures in this acceptance, whose actual CA00T PostgreSQL
  smoke ran explicitly.
- The runner found no `w80_ca00t*` schema residue.

## Playwright Evidence

Eight authenticated, contiguous captures are retained under
`reports/mybee/w80-ca00t7-approval-lines/`:

1. `001-three-line-editor.png`
2. `002-approval-inbox.png`
3. `003-role-pool-claimed.png`
4. `004-direct-decision.png`
5. `005-reference-only.png`
6. `006-rejected-result.png`
7. `007-correction-revision.png`
8. `008-resubmitted-revision.png`

The screen manifest digest is
`sha256:3695603e9e0d0d9c9c15bb17d449773eb2dce30a1b712b0de3e1989e2dcc4409`.
The captures prove separate approval, consent, and reference presentation;
atomic `담당하기`; a reference with no decision controls; mandatory rejection
reason; immutable rejected history; and a new revision before resubmission.

## Machine Evidence

- Protected receipt:
  `reports/deployment/mybee-w80-ca00t7-protected-acceptance.json`.
- Runner:
  `scripts/deployment/run_mybee_w80_ca00t7_protected_acceptance.py`.
- Browser runner:
  `apps/nex-ae-web/scripts/runMyBeeW80Ca00T7ProtectedAcceptance.mjs`.
- Playwright result: PASS, `8` screens and `9` checks.
- Actual PostgreSQL: PASS.
- Zero residue: PASS.

## Exit Decision

W80-CA00T.7 is complete. The line model is accepted on actual PostgreSQL and
authenticated Web surfaces. W80-CA00T.8 may run the canonical `ca00i7`
Repository Full Gate, freeze the final As-Built baseline, and resume the
CA00S.8B.7 installed Project/Budget parent journey.
