# W80-CA00P.2: PM and Member Directory Projection

## Objective

Project Manager and initial Project members must be selected from current,
same-Tenant authority data instead of free-form browser text.

## Implemented Boundary

- OA exposes active user identity, account, and display-name projections only
  after service trust and the applicant's current
  `project:application:create` authority are verified.
- EOS exposes only ACTIVE PRIMARY organization memberships and their active
  department code/name.
- AE intersects OA identity and EOS organization results by canonical
  `subject_id`; users missing either authority source are omitted.
- AE Web renders Project Manager and member selectors with account, name, and
  department while persisting only canonical `subject_id` and member role.
- Project owner remains the authenticated requester and company/default NVT
  remain server-derived; none of those fields is accepted from the browser.
- No database migration was introduced.
- The signed D04/D12 Tool OpenAPI digest remains unchanged: the EOS directory
  context route is a non-Tool internal authority projection and does not alter
  any admitted accounting operation or Skill input/output contract.

## Fail-Closed Rules

- suspended OA subject or membership: omitted;
- missing/inactive/non-primary EOS organization membership: omitted;
- malformed or drifted OA/EOS response: AE returns an invalid-response error;
- missing current applicant authority: denied;
- browser-supplied owner, company, NVT, or parent Project: rejected.

## Verification

- focused signed-Skill and AE directory regression: `71 passed`;
- OA Slice Gate: `1351 passed`, `15 skipped`, statement `96.34%`, branch
  `94.59%`;
- EOS Slice Gate: `2767 passed`, `78 skipped`, statement `96.68%`, branch
  `94.57%`;
- AE API Slice Gate: `7399 passed`, `57 skipped`, statement `96.38%`, branch
  `94.41%`;
- AE Web Slice Gate: `297 passed`, statement `97.78%`, branch `97.28%`;
- canonical EOS OpenAPI restored to immutable D04/D12 release digest
  `sha256:99f9e80bc1114077ee7d624b5e72474aad1e570bfd95cdd685f9da65f4d751c4`;
- TypeScript typecheck, Python Ruff, contract validation, ownership audit, and
  demo/product dependency audit pass.

