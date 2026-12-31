# W80-CA00Z-A.9P.2 HR-Purpose Key Admission and Strict Signed Owner/AE Consumer

- Date: `2026-12-31`.
- Status: `CLOSED_SIGNED_CONSUMER_AND_POSTGRES_COMPONENT`; installed payroll acceptance `NOT_GRANTED`.
- Contract: [A.9P design](mybee_phase1_w80_ca00za9p_payroll_attendance_contract.md).
- Predecessor: [A.9P.1 foundation](mybee_phase1_w80_ca00za9p1_payroll_attendance_foundation.md).
- Parent A.9: `NOT_GRANTED`; Stage B: `BLOCK`.

## Product Composition

| Boundary | Implementation |
|---|---|
| Shared custody | [Transit signer](../../services/_shared/nex_runtime/openbao_transit_signer.py) extracts the existing OA external RSA custody mechanics. [OA adapter](../../services/nex-oa/nex_oa/openbao_transit_signer.py) retains its public names, typed error/status, bounded input, one reauthentication and close semantics |
| Shared envelope | [RS256 envelope](../../services/_shared/nex_runtime/rs256_envelope.py) reuses existing compact-JWS encoding, strict JSON/segment parsing, public-key validation and cryptography-library signing verification. No new cryptographic algorithm/dependency or service-token policy weakening |
| HR key admission | [Typed trust and delivery](../../services/_shared/nex_runtime/hr_payroll_attestation.py): purpose-specific issuer/audience/type, public RSA-3072 keys, explicit ACTIVE/VERIFY_ONLY/REVOKED state and validity, unique canonical key fingerprints, OA-key exclusions and a required file digest pin |
| Operator enrollment | [Admission tool](../../scripts/deployment/admit_hr_payroll_key.py) reuses the existing operator-only Transit public-key projection. Reads an existing non-exportable dedicated key; does not create a key, register it as an OA issuer, issue business authority or export private material |
| Owner service | [Signed HR service](../../services/nex-hr/nex_hr/payroll_attestation.py) uses the P.1 reader before and after signing; binds the summary, source, current actor/company/OA revision and expiry. Invalid custody/signature/currentness never becomes an unsigned success |
| Owner API | [HR endpoint](../../services/nex-hr/nex_hr/payroll_attendance_api.py): `POST /internal/v1/payroll-attendance:resolve`, exact admitted `nex-ae-api` service caller and `hr:payroll-attendance:read`, no compatibility fallback |
| Public consumer | [AE client/facade](../../services/nex-ae-api/nex_ae_api/hr_payroll_facade.py): `GET /api/v1/hr/attendance/payroll-summary`, current browser payroll scope, strict typed selectors, duplicate refusal, signature/purpose/identity/source/time validation and no-store responses |
| DEBUG evidence | [HTTP evidence middleware](../../services/_shared/nex_runtime/diagnostic_http.py) supports server-registered metadata-only paths. Both payroll endpoints opt in: no query/header/body/summary/JWS capture even with LIVE_JOURNEY raw capture enabled |

HR runtime does not import the OA application. Only the operator enrollment tool
reuses OA's existing provisioning/public-projection helper. Shared custody uses
the existing HTTPS/CA/AppRole settings and bounded transport, not an HR-specific
HTTP stack. No extra owner, process, worker, queue, table or migration. No NSL
activation, payroll amount, deduction, payment or PayrollRun is implemented.

## Authority, Signature and Currentness

The P.1 COMPANY-context-only action is unchanged: no roster/workforce access,
administrative inheritance or accounting-approver inheritance. HR validates
current OA and company before reading an immutable monthly source. Only latest
CLOSED/COMPLETE snapshots are read; REOPENED never falls back to an old close.

AE creates a fresh random delivery nonce, forwards it in the trusted service
header `X-NeX-Payroll-Nonce`, and requires it in the signed claims. The browser
cannot select that nonce. This is delivery metadata, not a new business input
or summary-hash field. A recorded valid response cannot satisfy a new request.
Unknown query/body fields and duplicated selectors are rejected.

The protected header is exactly RS256 / `nex-hr-payroll-attendance+jwt` / admitted
key ID; no remote key URL, embedded key, alternate type/algorithm or OA access
token may substitute. Claims bind HR issuer, AE audience, subject, Tenant,
company, employee, period, summary/snapshot/close hashes, current OA revision,
company observation receipt, nonce and bounded times. Expiry is no later than
the authority expiry, key verification expiry or 60 seconds after issuance.

HR verifies the actual generated signature with the admitted public key, then
reauthorizes and reads the current source again. Revocation, company change,
reopen, reclose, source mismatch, OA revision drift or expiry withholds release.
The existing business summary hash remains deterministic; nonce/times/signature
are not replay identities. Signed evidence is an observation, not a bearer grant
or permission to commit payroll after later revocation/reopen.

### Observation Hash Is Not A Revision

The first actual PostgreSQL attempt correctly rejected a normal request because
the initial implementation compared two `company_authority_hash` values as
revisions. EOS `resolve_subject_company_context()` includes microsecond
`effective_at` in that hash, so renewed valid observations legitimately differ.
Preserve the first receipt in the signed claims. The second owner lookup must
again validate the same actor/Tenant/company and fresh current OA revision, and
the same immutable snapshot; do not demand byte equality of observation hashes.
No EOS contract, history completeness check, current-company check or OA grant
was weakened. R1 FAIL/cleanup and the correction regression are preserved.

## Key And Operator Configuration

Absent admission leaves the registered route unavailable (503), not unsigned.
An explicitly invalid admission/configuration fails closed. Runtime never
accepts TEST_FILE/inline private keys or falls back to general bootstrap/OA/NSL
credentials. The dedicated Transit resource name starts
`hr-payroll-attendance-`; runtime credentials must use the dedicated file pair.
Canonical key identity is normalized from RSA public numbers before fingerprint
comparison, including equivalent public-key encodings.

| Process | Explicit configuration |
|---|---|
| HR | `NEX_HR_PAYROLL_KEY_ADMISSION_FILE`, `NEX_HR_PAYROLL_KEY_ADMISSION_SHA256`, `NEX_HR_PAYROLL_TRANSIT_ROLE_ID_FILE`, `NEX_HR_PAYROLL_TRANSIT_SECRET_ID_FILE` |
| AE | `NEX_AE_HR_PAYROLL_KEY_ADMISSION_FILE`, `NEX_AE_HR_PAYROLL_KEY_ADMISSION_SHA256` plus its existing AE-to-HR token |
| Shared custody | Existing `NEX_OPENBAO_ADDR`, CA certificate and bounded timeout; runtime signing only in `staging_live` / `production` |
| Enrollment only | `NEX_HR_PAYROLL_PROVISIONING_ROLE_ID_FILE`, `NEX_HR_PAYROLL_PROVISIONING_SECRET_ID_FILE`; hash-pinned OA public JWKS exclusion input |

The operator tool accepts `--key-name`, `--key-version`, `--kid`, `--oa-jwks`,
`--oa-jwks-sha256`, `--verify-until`, optional `--previous` and `--output`.
It checks existing key metadata for non-exportability/no plaintext backup,
writes public admission once with restricted permissions, and prints its digest.
It does not provision policies/roles/keys automatically. `signing_policy()`
provides only the exact dedicated Transit sign resource's update capability.

Rotation creates a new immutable admission and pin; previous active keys become
VERIFY_ONLY with at most 60 seconds remaining overlap. Revoked, unknown and
out-of-window keys fail verification; VERIFY_ONLY cannot sign. Apply a reviewed
admission update/restart to both processes; this Slice does not claim hot key
revocation propagation or installed AppRole policy validation. Keep past public
admission files as evidence, never rewrite them or reuse an OA/NSL key.

## Contract And Packaging Admission

[P.2 admission builder](../../scripts/quality/build_mybee_w80_ca00za9p2_compatibility.py)
adds exactly one owner and one public read path plus their new models, and the
single payroll profile enum. Old paths/models retain their bodies. Only the
existing AE-to-HR service grant gains the exact new scope; old scope membership,
other service owners and the narrow human profile are checked explicitly.

- Snapshot: `domains/mybee/compatibility/platform.ca00za9p2.v1.lock.json`.
- Admission: `contracts/admissions/mybee/w80_hr_payroll_signed_read_platform_compatibility.v1.json`.
- Activation/rollback: `deployment/locks/mybee-hr-payroll-signed-read-{activation,rollback}.v1.json`.
- Active MyBee alias points at the new snapshot; installed acceptance and Stage B
  are not granted. Platform/NSL pins and previous immutable artifacts stay intact.
- Existing I.6A/I.4 builders verify their historical release while validating
  the admitted successor. Their old source/artifact bytes, unknown-grant/drift
  rejection and write-once guards remain tested, not silently regenerated.
- Existing OCI context descriptors include all four new release artifacts.
  No image build or installed promotion is claimed here.

Rollback disables the new read/key admission, explicitly revokes payroll grants
with current session invalidation, and requires a matching application/contract
release. No destructive schema rollback, old-grant revival or history deletion.

## Validation And Evidence

- Focused: **147 PASS** at `reports/quality/w80-ca00za9p2-focused-r4.xml`.
- Four new signed-contract/owner/API/AE modules: **100% statement /100% branch**,
  isolated `reports/quality/w80-ca00za9p2-focused-r4.coverage.json`.
- OA custody/envelope and predecessor/current admission: **69 PASS**,
  `reports/quality/w80-ca00za9p2-admission-regression-r1.xml`.
- Expanded OA/AE/EOS/shared verifier and historical admission: **230 PASS**,
  `reports/quality/w80-ca00za9p2-regression-r1.xml`.
- Actual OA/WC/EOS/HR PostgreSQL signed public-consumer R3: PASS,
  `reports/quality/w80-ca00za9p2-postgres-r3.xml` and matching `.db.json`.
  Reuse public reviewed history and AE setup/close, explicit OA Role/Group grant,
  real RSA payload signatures, nonempty 480-minute snapshot, signature replay
  refusal by nonce, current-scope revocation, expected-hash conflict, reopen and
  revision-3 reclose, reconnect/replay and preserved old close hash.
- All nine public row/schema inventories are unchanged and newly created isolated
  schemas are cleaned; pre-existing schemas are preserved, not called residue
  from this run.
  These are TEST_MOCK service HTTP/in-process component tests with real database
  authority and payload cryptography, not installed TLS/OpenBao custody proof.
  Reconnect is not relabelled as a container restart. Test roles do not certify
  production least privilege; fixture keys/transports do not certify custody.
- Fresh HR Slice Gate: **5/5 PASS**, **1,049 PASS /1 explicit legacy opt-in skip**,
  **99.57% statement /98.65% branch** (3,454/3,469 statements, 1,024/1,038
  branches). The skip is the separate I.6B entitlement-point PostgreSQL opt-in,
  not P.2; P.1/P.2 actual PostgreSQL cases ran. The unchanged floors are
  98%/96%; exclusions and quality policies are unchanged. Existing warnings are
  retained, not suppressed. Receipts:
  `reports/quality/w80-ca00za9p2-nex-hr-r1.gate.json`, matching `.coverage.json`
  and `.db.json`, and `reports/quality/w80-ca00za9h4c-p2-nex-hr-r1.log`.
- Ownership inventory: 2,175 test files; resolved missing/duplicate 0/0.
  `reports/quality/parallel/w80-ca00za9p2-ownership-r1.json`. Historical raw
  source-unowned/multi-owned counts remain visible, not relabelled zero.
- Reproducible current/historical admissions, Ruff and whitespace checks pass.
  Derived source/report identity index:
  `reports/quality/w80-ca00za9p2-closure-r1.json`. This binds working-tree source
  bytes and original reports; it is not a clean commit, signed custody receipt,
  rebuilt image, installed acceptance or Repository Full Gate.

No production key/custody credentials or payroll records were generated as test
authority. No DGX/provider call. Existing O/P/P.1 work and original receipts are
preserved. No commit or push is implied by this implementation request.

## Next Boundary

Only **A.9P.3 installed payroll projection acceptance** follows: reviewed actual
HR-purpose key/AppRole admission, runtime readiness/Compose delivery, positive
payroll vs ordinary/HR/admin separation, real restart/rotation/revocation,
numbered Playwright and DEBUG/redaction evidence and zero residue. Deployment
proxy/server access-log policy must also be inspected in that actual topology;
the metadata-only application evidence test does not certify independent proxy
logs. Parent A.9 and Stage B remain NOT_GRANTED/BLOCK until the remaining
installed payroll, post-commit ACK loss and DR/AG boundaries are proved.
