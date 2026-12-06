# W80-CA00P.1 Authority-Derived Project Application Defaults

## Scope

- fixed Project owner to the authenticated applicant while retaining the
  separate immutable applicant/owner audit fields;
- removed owner, company, parent Project, and NVT Project from the admitted AE
  browser write payload;
- resolved company from one ACTIVE PRIMARY EOS organization membership, its
  ACTIVE COMPANY ancestor, and an exact ACTIVE Legal Entity code binding;
- idempotently provisioned and resolved one ACTIVE `DEFAULT` NVT Project per
  Tenant with a deterministic UUID;
- preserved the resolved company and NVT identities in the immutable EOS
  application revision;
- failed closed before application persistence when organization or company
  authority was missing or ambiguous.

## Contract Effects

The EOS create/revise OpenAPI schemas now accept only user-owned Project draft
fields. Owner, company, NVT Project, applicant, Tenant, approval, and Project
registration identities are server-owned. Existing repository-level historical
draft construction remains compatible, while the installed product API always
uses the authority-bound service path.

## Verification

The immutable D04/D12 Tool release signs the complete EOS OpenAPI artifact. Its
historical Project Application input fields therefore remain in that canonical
artifact for release compatibility. They are not an authority boundary: AE does
not forward owner, company, NVT, or parent identifiers from the browser, and EOS
always resolves those values from current server-side authority.

- focused EOS and AE Project application regression: `50 passed`, `1 skipped`;
- the skipped case is the separately protected PostgreSQL smoke and is owned by
  W80-CA00P.6;
- Ruff: passed for all changed Python modules and tests;
- authority-default negative coverage proves zero application persistence when
  the applicant has no ACTIVE PRIMARY organization membership.

## Exit

W80-CA00P.1 is complete. W80-CA00P.2 may add the same-Tenant active user and
organization directory projection without restoring any authority-owned
browser field.
