# W80-CA00R.2 OA-to-AE-to-Web Display-Name Session Contract

**Status:** CLOSED

## Scope

- added an optional, bounded `subject_display_name` to the OA browser-session
  contract and positive examples;
- persisted the name inside the existing OA session metadata JSON, avoiding a
  schema migration;
- refreshed the projection from the current OA membership/subject snapshot on
  session read and introspection so a product API name reconciliation is visible
  without a new login;
- normalized the optional projection into AE Web session state and rendered the
  top-right identity as `account(display name)`;
- retained account-only rendering for legacy/mock sessions and removed all
  identity projection immediately for anonymous, expired, or logged-out state.

## Security And Compatibility

- display name is presentation data; stable subject ID remains the authority.
- contact data, organization detail, credentials, and private identity metadata
  are not added to the browser contract.
- browser-safe session metadata remains the existing boolean-only projection.
- malformed blank/non-string names fail closed in Web normalization.
- the new field is optional, so historical fixtures and mock sessions remain
  compatible.

## Verification

```text
pytest OA/AE session and administrative authority
  37 passed

node session client and identity presentation
  12 passed

TypeScript typecheck
  PASS

pytest contract validation and OA drift audit
  39 passed

repository contract tree
  PASS (schemas=284, examples=324, negative_examples=261, openapi=10)
```

The installed PostgreSQL login/refresh and Playwright header evidence remain in
W80-CA00R.6, where they are verified against the same release set as the
evidence-aware Account policy.
