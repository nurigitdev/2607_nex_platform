# W80-CA00R.3 Evidence-Aware Semantic Account Policy

## Status

- State: CLOSED
- Date: 2026-12-10
- Database migration: none
- New table or queue: none
- Remote provider: not required

## Product Boundary

MyBee now selects semantic Account keys from one immutable, versioned policy
using expense purpose, settlement method, transaction currency, and admitted
evidence kind. The policy contains no Tenant, Project, employee, counterparty,
amount, or scenario identity.

The initial admitted mappings are:

| Purpose | Settlement | Currency | Evidence | Debit | Credit |
| --- | --- | --- | --- | --- | --- |
| `EMPLOYEE_MEAL` | `CORPORATE_CARD` | `KRW` | card receipt or tax invoice | `MB-COA-SGA-EMPLOYEE-BENEFIT` | `MB-COA-OTHER-PAYABLES` |
| `TRANSPORTATION` | `PERSONAL_REIMBURSEMENT` | `KRW` | receipt or card receipt | `MB-COA-SGA-TRAVEL` | `MB-COA-OTHER-PAYABLES` |

The policy returns semantic keys rather than Account UUIDs. EOS remains the
authority that resolves those keys against the active Company COA, accounting
period, currency, Project authorization, and approval policies.

## Compatibility And Failure Policy

The original five-field `BusinessRequestContext.transaction` shape remains
valid only through an explicit `HISTORICAL_REPLAY_ONLY` selection. A new
request must provide all three typed fields (`expense_purpose`,
`settlement_method`, `evidence_kind`) together. Partial, unsupported,
ambiguous, currency-incompatible, and evidence-incompatible combinations fail
closed without a generic Account fallback.

Prompt v17 requests the typed candidates and requires clarification when the
semantic combination cannot be determined. Candidate values remain untrusted;
the immutable policy and EOS Company COA remain authoritative.

## Installed Release

- semantic policy version: `1.0.0`
- policy hash:
  `sha256:95fc5028acb0c8ecadf1e91c618402053c3a91a32181f4094e5d1af8a9e284fd`
- transaction-preparation adapter: `1.4.0`
- preparation registry hash:
  `sha256:34cf777737b8d733f9c620fa9677cdf65ba8cd9c9e5037a80a6b0de9867aec1d`
- Product coordinator registry version: `6`
- activation/rollback release: `v8`
- activation hash:
  `sha256:5f2bffc4c3415cc8e29f4602aeab013d92aa744dae48c0dba13b37c69c05ca3a`

Historical activation files remain unchanged. Canonical Compose and OCI
defaults now select v8, and the AE runtime build context includes the immutable
semantic policy file. The installed acceptance COA seed admits the approved
employee-benefit, travel, and other-payables leaves while preserving the old
pair solely for historical replay.

## Verification

- focused policy/context/authority/prompt/activation regression: `228 passed`
- canonical packaging regression: `23 passed`
- contract validation: PASS (`284` schemas, `324` examples, `261` negative
  examples, `10` OpenAPI documents)
- AE Slice Gate: PASS (`7,637 passed`, `57` protected skips)
- AE statement coverage: `96.34%`
- AE branch coverage: `94.27%`
- AE product coverage: statement `96.89%`, branch `94.53%`
- Golden Journey transition audit: PASS
- product dependency audit: PASS
- coverage ownership audit: PASS
- Ruff and `git diff --check`: PASS

Evidence: `reports/quality/w80-ca00r3-ae-slice-gate.json`.

Actual PostgreSQL account resolution, requester revision, and the dinner/taxi
installed journeys remain deliberately assigned to W80-CA00R.4 and `.6`.
