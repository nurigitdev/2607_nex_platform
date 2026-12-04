# W80-CA00O.8 Protected PostgreSQL, Playwright, and Restart Gate

## Status

- State: CLOSED
- Date: 2026-12-05
- Source revision: `2f4a839f3a41c48185990c4e6328678676003bd9`
- Database migration: existing OA, AE, WC, and EOS heads admitted; no O.8 migration
- Remote provider: actual Qwen3.8-Flash-Next generation provider
- Installed topology: canonical Docker Compose release set

## Protected Product Journey

The installed journey started from the `MASTER_DATA_ONLY` profile. Its Project
shortcut inventory was empty: no ACTIVE Project, membership, OA entitlement,
Project Agent, Project work-code, allocation plan, or Project-scoped accounting
outcome was seeded.

The protected flow then proved the product boundary end to end:

1. the authenticated applicant created and submitted Project request
   `TB6FR260001` with an independent owner and Project Manager;
2. two committee stages approved the exact immutable revision through WC;
3. EOS allocated registration Project Code `TB6FD260001` and created one ACTIVE
   Project with the approved membership and company binding;
4. the EOS lifecycle outbox converged to four OA Project grants and one AE
   Project Agent, with no pending outbox row;
5. D12 Project business readiness was activated through the admitted signed
   operation and exact replay returned the same authority;
6. the downstream proposal, spend, evidence, VoucherCandidate, accounting
   approval, NSL WRITE, immutable Journal, IA result, and workspace ACK used the
   newly approved Project Code;
7. OA, AE, WC, and EOS restart restored the same lineage and cardinality;
8. cross-Tenant access returned `403`, replay remained idempotent, and all
   runtime/outbox queues returned to zero.

The live generation identity was `Qwen3.8-Flash-Next` at immutable revision
`hf:fc694b54fb0174e0913e6adf86691ef85a4ead47`. No raw prompt, token, secret,
or private provider payload was written to the release receipt.

## Installed Evidence

- Installed receipt:
  `reports/deployment/mybee-w80-ca00m10-tenant-to-journal.json`
- Screen evidence directory:
  `reports/mybee/w80-ca00m10-tenant-to-journal`
- Captures: 20 authenticated screenshots, including Project DRAFT, submission,
  both committee stages, ACTIVE/readiness, downstream accounting, restart
  access history, and restored workspace result
- OCI release-set receipt:
  `reports/deployment/canonical-platform-oci-image-build.json`
- AE runtime image receipt:
  `reports/deployment/canonical-platform-ae-runtime-image.json`
- Release-set digest:
  `sha256:04f8f1fd3f4b2610406ceae57b7272203c6abdbd39e1023aa283e3e525e7f791`

The authoritative database receipt recorded exactly one proposal, one
evidence-ready spend execution, one immutable spend evidence, one
VoucherCandidate, one immutable Journal, one succeeded Agent result, and one
acknowledged workspace delivery before and after restart. Project attribution
and all proposal-to-spend-to-voucher-to-Journal references remained stable.

## Verification

- Actual OA, AE, WC, and EOS PostgreSQL protected tests: `242 passed`
- Installed Compose, actual PostgreSQL, actual test PostgreSQL, actual
  Playwright, and actual remote generation: PASS
- Restart readiness: OA, AE, WC, and EOS all `READY`
- Replay, cross-Tenant denial, SoD, zero-residue, and secret-redaction checks:
  PASS
- Repository Full Gate run:
  `w80-ca00o8-final-2f4a839f`
- Parallel full test phase: PASS, `1,928` test files, two owner lanes plus
  serial integration/repository closure
- Coverage: statement `96.00%`, branch `94.73%`
- Product coverage: statement `98.09%`, branch `96.43%`
- Harness coverage: statement `93.53%`, branch `91.43%`
- Contracts: 281 schemas, 322 examples, 260 negative examples, and 10 OpenAPI
  documents passed
- AE Web: 434 Node tests, 227 React tests, typecheck, production cutover, and
  Full Web Acceptance PASS
- Full Web Acceptance: 6 journeys, 71 checks, 16 screenshots, 0 failures

The final Web correction aligned the workspace smoke with the canonical
voucher presentation: currency is displayed once at the document level, while
debit, credit, account, and total rows render amounts without a repeated
currency prefix. No product behavior changed for that correction.

## Closure Decision

W80-CA00O is CLOSED. The canonical installed journey no longer relies on an
ACTIVE Project seed and proves Project application, committee approval,
registration, authority/Agent handoff, and Project-scoped accounting through
the installed product runtime.
