# W80-CA00Z-A.9I.2A HR Cancellation Basis Read Contract And EOS Dependency

- Date: 2026-12-29.
- Status: CLOSED_OWNER_READ_DEPENDENCY_I2_RESUME_READY.
- Source base: 78f7c0f7c8ef630c6bf96bac23ee2b6023f221e1, with uncommitted I.1 work retained.
- Parent A.9: NOT_GRANTED; Stage B: BLOCK.
- Cancellation catalog/approval/materialization activation: NOT_ADMITTED.

## Boundary

Close the [I.2 source-audit prerequisite](mybee_phase1_w80_ca00za9i2_owner_entry_audit.md),
not I.2's approval producer or I.3's compensation consumer. No new table, queue,
process, DB migration, NSL operation, browser endpoint or automatic user grant
is added. Do not infer a period from a calendar year or current balance.

The [typed owner contract](../../services/_shared/nex_runtime/hr_leave_basis_contracts.py)
defines the canonical operation HR.LEAVE_CANCELLATION_BASIS.RESOLVE and
POST /internal/v1/leave-cancellation-basis:resolve. Query scope and unique targets
are strictly typed and bounded to 366 effects from one original document and
revision. Target order is canonical. Original schema/hash/identity, receipt,
ledger pair, entitlement period and affected-month coverage are validated.

There is deliberately no ready_to_submit, approved, restored or quota-reserved
field. PENDING means no matching HR receipt has been applied; it is not proof
of a valid EOS source. EOS independently validates the approved original before
requesting HR facts. A mixture of applied and pending targets cannot authorize
a cancellation.

## HR Owner Read

[HrLeaveCancellationBasisSource](../../services/nex-hr/nex_hr/leave_cancellation_basis.py)
uses the existing receipt, leave-event and period-close tables in one PostgreSQL
REPEATABLE READ, READ ONLY transaction, with a 3-second per-statement timeout
and explicit rollback. Clock/expiry is based on the beginning of the read,
not its completion. An expired observation fails closed.
Ordinary operational request logging remains on the existing logging boundary;
READ ONLY protects the business-fact transaction, not the suppression of logs.

- Resolve original receipts by the existing tenant/effect unique index.
- Resolve exact UUID5 RESERVE/USE events and opening CREDIT by ledger PK.
- Derive the original entitlement period from the applied HR receipt, then
  require the proven immutable opening and matching company timezone.
- Verify original scope, case/decision/hash, quantities, effective dates, receipt
  references and event semantic hashes; do not accept a hash-only legacy upgrade.
- Resolve only affected calendar months, using the latest immutable close revision.
  No close row is explicitly observed as OPEN; CLOSED and REOPENED retain their
  close identity/revision/hash.
- An overlapping non-calendar close cannot be silently treated as OPEN and is
  rejected. The existing broader close contract is not rewritten.
- No unrestricted tenant-history row collection, entitlement issuance, original
  update, cancellation INSERT or reservation occurs.

Existing indexes support these exact lookups. I.1's migration and required
migration admission remain unchanged. A read snapshot does not prevent a later
close, delivery or authority change: I.2 must re-read; I.3 must serialize and
recheck independently before any materialization.

## Signed Service And EOS Composition

The [HR route](../../services/nex-hr/nex_hr/leave_cancellation_basis_api.py)
requires service:call and the dedicated hr:leave-cancellation-basis:read scope,
a SIGNED token and nex-eos caller. A mock token is denied even in TEST_MOCK
rollout. Existing admission verifies issuer/signature/audience/expiry/scope;
the established READ introspection policy is unchanged. This is not a claim of
immediate service-credential revocation beyond that existing policy.

Only the existing NEX_EOS_TO_HR_SERVICE_TOKEN canonical grant gains this read
scope. No new credential mechanism, user/role profile grant or AE access is
introduced. Installed startup must issue a fresh bounded token with the updated
grant; an old token without the scope is denied, not silently upgraded.
Existing credential allowed-scopes must be provisioned through the ordinary OA
owner workflow before startup issuance; no direct DB credential repair is used.

The [strict client and EOS resolver](../../services/nex-eos/nex_eos/hr_leave_cancellation_basis.py)
reuse the existing HR URL/service-token configuration. Installation requires an
explicit HTTPS owner; component transports are explicit. Responses have a 4 MiB
bound, no redirects, typed status mapping, exact query/hash binding and a maximum
60-second freshness interval. Denial/outage/malformed/expired responses do not
become a PENDING or OPEN success. Tokens and transport details are not exposed
in errors or object representations.

The EOS resolver checks fresh current OA cancellation scope, active employee,
current organization/company and the existing independently approved EOS source.
It derives company/employee/timezone/effect hashes from those owners, not Browser
input. It rechecks current OA after the HR read. The Browser's reason and
requested cancellation quantity are not sent to this fact-read API.

Both factories are wired: HR constructs the source from its own session factory;
EOS constructs its resolver only with its own persistence, OA dependency and
explicit HR endpoint/token. EOS never imports an HR repository or connects to
an HR database. The basis read is not yet exposed as a public cancellation
preview or an enabled cancellation handler.

## Additive Contract Admission

The [HR OpenAPI](../../contracts/openapi/nex-hr.openapi.yaml) adds only the owner
read operation and twelve transitive typed schemas, plus its version change.
Every pre-existing path and schema body is preserved.

The [write-once builder](../../scripts/quality/build_mybee_w80_ca00za9i2a_compatibility.py)
emits a [new snapshot](../../domains/mybee/compatibility/platform.ca00za9i2a.v1.lock.json)
and [review receipt](../../contracts/admissions/mybee/w80_leave_cancellation_basis_platform_compatibility.v1.json).
Only the active alias advances; all older snapshots/admissions retain their
bytes. The builder rejects changes to other owners, existing v2/operations or
unreviewed HR routes/components. NSL wheel/locks, READ artifacts and policy
activation/rollback locks are untouched. Compatibility admission is not
cancellation or installed activation.

H.3 regression now verifies its exact historical contracts at the immutable
entry revision. Its builder test runs in an isolated frozen tree; even --write
cannot overwrite the current alias. Current-lock validation remains exact.
No expected hash, old receipt or lock check is weakened.

## Verification

| Check | Result |
|---|---|
| New focused contracts/source/API/client/admission plus actual PG | 123 passed, no skips; reports/quality/w80-ca00za9i2a-focused-r1.xml |
| New targeted coverage | Contract, initial EOS client/resolver and HR API: 100% statement/branch; initial HR source: 97/98 statements, all 30 branches; focused-coverage-r1.json |
| Final HR source/API coverage | Both 100% statement / 100% branch in the HR owner Gate, without merging supplemental coverage |
| Actual four-owner PostgreSQL and network TLS read | 3 passed; w80-ca00za9i2a-postgres-r4.xml; includes mixed APPLIED/PENDING and current cross-Tenant refusal |
| Historical/current compatibility regression | 20 passed; w80-ca00za9i2a-admission-r1.xml |
| HR owner Gate | 799 passed, no skips; 5/5 commands, 244.040s; 99.632230% statement / 98.633257% branch; w80-ca00za9i2a-nex-hr-r1.gate.json |
| EOS owner Gate | 3,855 passed / 92 existing opt-in skipped; 5/5 commands, 512.303s; 96.749117% statement / 94.084844% branch against unchanged 95%/94%; w80-ca00za9i2a-nex-eos-r1.gate.json |
| Final EOS client/resolver/factory coverage | 100% statement / 100% branch in the EOS owner Gate; includes configuration and mid-read user-revocation regressions |
| Test ownership | 2,140 files exactly once; zero resolved missing/duplicate; reports/quality/parallel/w80-ca00za9i2a-ownership.json |
| Public DB boundary | All nine public snapshot hashes unchanged during focused and standalone PG runs |
| New mutation proof | HR/EOS receipt/ledger/close/document/operation/outbox hashes unchanged around each read |
| Isolated schema cleanup | Existing DB-identity admission and teardown reused for OA/WC/EOS/HR |
| Installed Compose/OCI/Playwright/Repository Full Gate/DGX | Not run, not claimed |
| Source-bound evidence index | reports/quality/w80-ca00za9i2a-evidence-r1.json; current working-tree and receipt hashes, not a clean-source/installed release receipt |

Actual PG business setup reuses the existing public AE entitlement command,
OA authorization and real WC/EOS approval path. The new basis leg uses a real
loopback TLS socket, verified server certificate and signed-token admission,
not MockTransport. Tests prove pending/applied, multiple original effects,
current user revocation, historical period retention across year end, actual
close/reopen, reconnect/replay and PostgreSQL-enforced read-only behavior.
The final R4 smoke adds test-only mixed-delivery/cross-Tenant assertions after
the HR Gate; HR product sources remain unchanged. No fresh exact-head Full Gate
or combined supplemental-coverage claim is made.

The basis leg's signing key/verifier is test-local; existing upstream transports
remain explicitly owner components. This is not installed Compose/live-OA PKI
acceptance, a cancellation approval or certification of production DB-role
least privilege. SQLite corruption/serialization probes are separate and never
used to manufacture positive installed authority. The only direct PG INSERT
attempt in the new tests is an expected-to-fail read-only negative control.

Preserve failed receipts. Initial schema snapshots referenced an incorrect EOS
revision table name, and the initial month input counted full work plus approved
leave. Fix test inputs to the canonical table and a partial worked day; do not
weaken close validation. A subsequent PG run caught empty IN expansion against
text event IDs on the PENDING path; omit that empty ledger lookup rather than
manufacture events or loosen PostgreSQL typing. Hash generation normalizes typed
nested facts/defaults/UTC before sealing. All earlier failures remain separate.

## Handoff

I.2 can consume this owner read to build its policy-bound preview and independent
approval source. It must still serialize original EOS operations, count all
COMMITTED cancellation authorities including undelivered ones and atomically
persist its source/outbox. HR independently enforces conservation/month locks
in I.3. ACTIVE denial, v2 identity/protection and parent A.9/Stage-B blocks remain.
No commit or push is included.

## Subsequent I.2 Consumption

[I.2](mybee_phase1_w80_ca00za9i2_eos_cancellation_workflow.md) now consumes the
owner read, adds explicit approval/source/outbox and admits the HR-only
cancellation source GET. This I.2A snapshot/admission remains immutable; its
builder tests reproduce exact historical EOS input while the new versioned
snapshot becomes the active alias. Original v2 models, HR storage protection
and parent A.9/Stage-B blocks are not relaxed.
