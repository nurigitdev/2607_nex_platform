# W80-CA00S.8B.6 IA/PA Installed Activation

Status: **CLOSED**
Closed: 2026-12-13

## Product Boundary

- The canonical IA operation is `PROJECT.APPLICATION.CREATE`.
- IA emits only untrusted scalar Project and Budget candidates. EOS and OA
  remain authoritative for Company, NVT, Mother/Child context, COA, identity,
  Project approval, and Budget authority.
- IA and the menu converge on the existing protected EOS Project application
  DRAFT command. Activation never submits or approves the application.
- The user must explicitly review and submit the resulting DRAFT.
- PA does not exist before Project activation. After activation it reuses the
  established D12 readiness and W80-CA00S.8B.5 Product APIs for detailed Budget
  assistance; no PA-only queue, store, approval, or authority path was added.

## Implementation

- Added a generic Project-application domain intent activator for ROUGH and
  ACCOUNT_DETAILED candidates.
- Registered the activator in the installed product registry with fail-closed
  optional dependency injection.
- Derived the EOS application identity deterministically from Tenant and
  durable WorkIntent identity, so response loss and exact replay cannot create
  another application.
- Resolved PM and optional members through the OA directory and rejected
  ambiguous, inactive, malformed, or cross-scope identity responses.
- Bound the owner-visible result to an immutable receipt hash and exposed no
  internal Project UUID, authority hash, proof, token, or provider endpoint.
- Added no migration, queue, worker, or scenario-specific mapping.

## Live Contract Correction

The first ambiguous DGX request exposed a real prompt/runtime mismatch: the
provider returned nine clarification questions while the strict candidate
schema admits at most four. The parser was not relaxed.

- Prompt `v18` is preserved as replay-only history.
- Active prompt `v19` explicitly limits reasons and questions to four and asks
  the provider to combine related missing Project and Budget fields.
- Exact and ambiguous requests were rerun at temperature zero through the MO
  remote-generation adapter.
- The exact request produced `PROJECT.APPLICATION.CREATE`,
  `ACCOUNT_DETAILED`, two contiguous Account lines, no authority fields, and
  confidence `0.98`.
- The ambiguous request produced the same canonical intent, no invented
  parameters, two reasons, four questions, and confidence `0.95`.

## Verification

- Focused Project activation and prompt/persistence regression: `156 passed`.
- Project application activation module: statement `100%`, branch `100%`.
- AE Slice Gate: `7,728 passed`, `58 skipped`.
- AE statement coverage: `96.31%`; branch coverage: `94.14%`.
- Product ownership coverage: statement `96.85%`; branch `94.39%`.
- Contract validation: `285` schemas, `324` examples, `261` negative
  examples, and `10` OpenAPI documents passed.
- Golden transition, demo/product dependency, and AE ownership audits passed.
- Actual `nex_ae_test` PostgreSQL smoke passed with an isolated schema:
  migration head admission, `v18` replay-only to `v19` active binding upgrade,
  process-store restart, history verification, cleanup, and zero residue.
- DGX preflight observed exactly `Qwen3.8-Flash-Next` at the canonical `9111`
  endpoint. The admitted immutable revision was
  `hf:fc694b54fb0174e0913e6adf86691ef85a4ead47`.
- Live evidence retained no API key, raw prompt, provider output, private
  Project content, or endpoint credential.
- Coverage report:
  `reports/quality/w80-ca00s8b6-nex-ae-api.coverage.json`.

## Handoff

W80-CA00S.8B.7 may now execute installed ROUGH, ACCOUNT_DETAILED, and later
amendment journeys with authenticated Playwright evidence and the Repository
Full Gate. The parent closure must keep the DRAFT review stop, committee-owned
initial Budget authority, independent PA/D12 readiness, and provider-neutral
runtime composition.
