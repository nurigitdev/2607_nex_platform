# W80-CA00W-B.8: IA Temporal Intent And Result Publication

## Status

- State: COMPLETE
- Parent: `W80-CA00W-B`
- Runtime profile: `VERIFIED_PRODUCT_RELEASE`
- DB migration: none
- New process, worker, queue, or image: none
- Remote provider: not required for this Slice

## Product Boundary

This Slice exposes the four temporal Project capabilities admitted in B.7 to
IA intent activation and owner-safe Workspace publication. It reuses the
installed Agent Runtime, admitted NSL artifacts, and canonical EOS owner
handlers.

1. Intent prompt v20 distinguishes Project/P&L LIST and GET reads from the
   explicit `FINANCE.PROJECT_PNL.RECONCILE` command.
2. The temporal intent activator accepts only Project identity, temporal,
   status, pagination, and projection parameters. Tenant, subject, Company,
   Project UUID, OA decision, and authority references supplied by the model
   are rejected.
3. `PROJECT.PROJECT.GET` and `FINANCE.PROJECT_PNL.GET` resolve an exact Project
   Code or one unique Project name through the EOS Stage A owner handler. No
   first-candidate fallback is allowed.
4. Project P&L activation derives `company_id` from the requester's effective
   primary organization membership and active LegalEntity in EOS. The
   authority response is tenant/subject scoped and semantic-hash bound.
5. Ambiguous Project identity, conflicting period fields, incomplete periods,
   and ambiguous `close`/`종료` status requests return a bounded clarification
   instead of guessing.
6. AgentContext records the temporal owner-handler contract, exact Project
   Stage A evidence where applicable, and subject-to-Company authority where
   required. Final AgentContext remains role- and execution-scoped.
7. All four owner results converge on one strict `MYBEE.TEMPORAL_READ`
   Workspace summary. Internal Project UUIDs, Company UUIDs, decision refs,
   OA revisions, raw owner payloads, and hidden authority evidence are not
   published.
8. The Korean-default Web projection presents Project identity, lifecycle,
   membership role, period, freshness, and admitted P&L totals while retaining
   strict field admission.
9. Existing temporal NSL String contracts use the canonical `__NONE__`
   sentinel for optional cursor and projection version values. AE adapters
   translate the sentinel back to absence without changing signed Skill
   sources or artifact hashes.

## Compatibility And Failure Policy

- Existing prompt v19 is retained as replay-only history; v20 is the active
  prompt.
- The active registry v10 and B.7 activation/rollback locks are unchanged.
- Incomplete EOS URL/token configuration fails startup when any temporal
  capability is active.
- EOS timeout, malformed response, scope/hash drift, ambiguous Project or
  Company authority, and unsupported candidate parameters fail closed.
- Generation unavailability retains the existing deterministic pipeline
  fallback; no direct Web-to-EOS or scenario-specific business path is added.

## Verification

- Focused Python intent, prompt, authority, summary, runtime, and compatibility
  regression: PASS (`119 passed`, `1 skipped`; runtime/NSL compatibility
  `82 passed`, `1 skipped`; final AE/EOS authority focus `32 passed`)
- Web strict parser: PASS (`11 passed`)
- Web presentation: PASS (`2 passed`)
- Web TypeScript typecheck: PASS
- Ruff and diff hygiene: PASS
- AE Slice Gate: PASS (`7,996 passed`, `58 skipped`; statement `96.27%`,
  branch `94.06%`; `788.699s`)
- EOS Slice Gate: PASS (statement `96.49%`, branch `94.05%`; contract,
  transition, and product-dependency audits PASS; `399.649s`)

## Next Boundary

`W80-CA00W-B.9` may now run the actual PostgreSQL current/historical matrices,
menu/IA equivalence, restart/replay/cursor/rollback acceptance, and the live
generation and Playwright boundary. Live DGX execution still requires explicit
availability confirmation immediately before the run.
