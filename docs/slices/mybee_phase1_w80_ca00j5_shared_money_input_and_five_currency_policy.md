# W80-CA00J.5 Shared MoneyInput, Formatter, and Five-Currency Policy

## Status

COMPLETE / CHECKPOINT PASSED

## Canonical Policy

- `KRW`, `JPY`, and `VND` accept and display zero fractional digits.
- `USD` and `CNY` accept and display exactly two fractional digits.
- Currency codes remain visible and all amount presentation uses tabular,
  right-aligned numerals.
- Editable and wire values remain canonical decimal strings. JavaScript
  floating point is not an amount authority.
- Grouped paste is admitted after separator removal; malformed, unsupported,
  negative-not-allowed, and excess-fraction values remain visible as distinct
  invalid UI state without mutating the caller's admitted value.
- Existing `Numeric(20,4)` values may shed only excess trailing zeroes at the
  presentation boundary. A non-zero precision loss is rejected rather than
  rounded silently.

## Shared Components

- `shared/money/moneyPolicy.ts` owns supported currencies, precision,
  canonicalization, formatting, and exact minor-unit summation.
- `shared/money/MoneyInput.tsx` owns accessible amount entry, optional currency
  selection, fixed-currency display, grouping, validation, paste, and mobile
  input behavior.
- Proposal, approval, Workspace result, voucher draft/list/review, and
  electronic-approval MONEY fields consume the shared contract.
- Voucher debit/credit totals use exact `BigInt` minor-unit arithmetic instead
  of `Number` conversion.

## Scope Boundaries

- No persistence, API, FX, conversion, or mixed-currency balancing contract
  changed.
- Negative values remain disabled unless a domain consumer explicitly opts in.
- FX rates and functional-currency conversion values do not use this component.
- W80-CA00J.6 owns actual PostgreSQL and authenticated Playwright evidence for
  all five presentation profiles.

## Verification

- Money policy and component tests cover five currencies, grouped paste,
  invalid and excess precision, large values above JavaScript's safe integer,
  stored trailing-zero adaptation, exact summation, negative policy, fixed
  currency, and selectable currency.
- Focused affected-surface tests: `55 passed`.
- Full React component regression: `183 passed` across `40` files.
- TypeScript typecheck: passed.
- Vite production build: passed; existing non-blocking module-directive and
  bundle-size warnings remain unchanged.

## Checkpoint

- Parallel Checkpoint run:
  `checkpoint-20261129t071630z-7344c8a5`.
- Result: `23,723 passed`, `199 skipped` across `1,768` owned test files.
- Combined statement coverage: `98.09%` (`95.00%` threshold).
- Combined branch coverage: `96.49%` (`94.00%` threshold).
- Contract validation: `280` schemas, `322` examples, `260` negative examples,
  and `10` OpenAPI documents passed.
- Golden Journey transition audit and demo/product dependency audit passed with
  zero findings.
- Total duration: `1,867.669s`; service-owner lanes ran in parallel while the
  cross-service integration and repository lanes remained serial.
- The first Checkpoint run correctly detected the newly admitted AE facade's
  loopback default in the exact deployment-coupling inventory. The inventory
  baseline was reconciled from `55/34` to `56/35` occurrences/files, its
  focused audit passed, and the complete Checkpoint was rerun successfully.
