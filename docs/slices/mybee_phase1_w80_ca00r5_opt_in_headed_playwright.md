# W80-CA00R.5: Opt-In Headed Playwright Profile

## Outcome

The shared installed MyBee Playwright launcher now supports an explicit,
operator-visible browser profile without changing automated Gate defaults.

- `NEX_MYBEE_PLAYWRIGHT_HEADED=1` is the only value that enables headed mode.
- `NEX_MYBEE_PLAYWRIGHT_SLOW_MO_MS` accepts `0..2000` only while headed mode is
  enabled.
- Missing settings preserve the canonical headless profile.
- Invalid, fractional, negative, or unbounded values fail before Chromium is
  launched.
- Product timeouts, assertions, numbered screenshots, reports, and cleanup are
  identical in both profiles.
- Protected journey evidence records `HEADLESS` or `HEADED` and the admitted
  slow-motion value; it records no display, executable, credential, or prompt
  value.

## Product Boundary

The profile is implemented in the shared MyBee browser launcher used by the
installed protected matrix, dinner-voucher, and taxi-voucher journeys. No
Tenant, Project, expense, user, or scenario branch was introduced. CI, Slice,
Checkpoint, and Repository Full Gates remain headless unless an operator
explicitly opts in outside those default commands.

## Verification

- shared profile parsing and launch-option unit tests: PASS;
- invalid profile, negative/unbounded value, and headless slow-motion
  fail-closed branches: PASS;
- protected dinner/taxi runner regression: `15 passed`;
- canonical AE Web Node regression: `440 passed`;
- React regression: `239 passed`;
- TypeScript and browser-security audits: PASS;
- production cutover acceptance: `10 checks` PASS;
- full Web acceptance: `6 journeys`, `71 checks`, and `16 screenshots` PASS.

The generic Python Slice Gate profile for `nex-ae-web` has no Python coverage
target. Its attempted wrapper run completed all `297` selected Python tests but
then failed while looking for a Python coverage JSON that this profile does not
produce. This is a quality-runner limitation, not a product regression; the
canonical JavaScript, React, TypeScript, security, production-cutover, and full
Web verification commands above are the admitted `.5` evidence.
