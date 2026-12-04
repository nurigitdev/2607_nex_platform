# W80-CA00O.2 AE Project Application Facade

## Status

- Slice: `W80-CA00O.2`
- Status: `IMPLEMENTED_AND_VERIFIED`
- Date: `2026-12-04`
- Database migration: none
- Remote provider: not required

## Implementation

The AE API now owns the authenticated browser boundary for Project
applications. It exposes list, create, get, revise, submit, and
request-approval routes under `/api/v1/project-applications` and calls the
canonical EOS operations with signed service trust.

The facade derives Tenant and applicant identity from the authenticated
session. Browser payloads cannot set applicant, Tenant, registration code,
approval evidence, lifecycle state, or synchronization state. Create generates
the internal application UUID in AE; list and read projections return stable
request and Project codes rather than internal authority identities.

Revision and submission commands preserve the EOS expected-version boundary.
Idempotency keys are forwarded without replacing EOS command semantics. Typed
dependency responses distinguish invalid input, owner denial, optimistic
conflict, terminal state, and unavailable service behavior.

## Release-Chain Reconciliation

The EOS OpenAPI extension from `W80-CA00O.1` changed the canonical source byte
digest. The fail-closed W70 Tool admission correctly rejected the stale source
binding during the AE Gate. This Slice therefore advanced the existing
immutable chain without changing its 18 admitted operations:

1. EOS OpenAPI source digest and Tool admission attestation;
2. D04/D12 Skill-Pack authority references and manifest attestations;
3. candidate bundle locks and product capability registry;
4. W70 Foundation Gate receipt; and
5. MyBee AE/EOS OpenAPI compatibility lock.

All values were calculated with the repository semantic-hash helpers and the
canonical W70 release builder. No activation state, Tool operation, Skill
source, NSL runtime, or business fixture changed.

## Verification

Focused facade and existing Project facade regression:

```text
34 passed
```

W70 admission, Skill-Pack, registry, Foundation Gate, and facade regression:

```text
203 passed
```

AE Slice Gate:

```text
7358 passed, 57 skipped
statement coverage: 96.35% (threshold 95.00%)
branch coverage: 94.34% (threshold 94.00%)
```

The protected PostgreSQL tests remain scheduled for `W80-CA00O.8`, where EOS,
WC, OA, and AE are exercised together. This Slice changes no persistence
schema and does not require a model provider.

## Preserved Boundaries

- EOS remains the Project application and revision SoR.
- OA session authority remains the source of Tenant and applicant identity.
- The browser sees no EOS internal route or raw authority payload.
- Direct ACTIVE Project creation remains retired.
- No parallel application table, queue, approval engine, or read model was
  introduced.

## Handoff

`W80-CA00O.2` is closed. `W80-CA00O.3` may add the Project application
navigation and DRAFT editor over this facade.
