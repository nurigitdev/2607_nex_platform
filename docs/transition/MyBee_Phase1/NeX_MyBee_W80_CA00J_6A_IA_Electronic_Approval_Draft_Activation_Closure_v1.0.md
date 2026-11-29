# NeX MyBee W80-CA00J.6A IA Electronic Approval Draft Activation Closure v1.0

Status: CONTROLLED AMENDMENT / IMPLEMENTATION AUTHORITY

## 1. Problem

W80-CA00J.4 admitted the authenticated menu path for electronic approval
drafts, but the installed IA semantic path had no product activation contract
for the same EOS draft boundary. An IA prompt could therefore be classified and
planned without resolving an active catalog definition or creating the
owner-scoped draft exposed by the menu.

This is a product activation gap, not a reason to add a document-type-specific
queue, table, fixture, or scenario runtime.

## 2. Decision

The canonical IA intent is:

`GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.CREATE`

The intent candidate contains only untrusted scalar selectors and values. The
installed domain intent activator must query the tenant's active EOS catalog,
resolve exactly one definition, validate the definition template, and call the
same protected EOS `GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.CREATE` DRAFT command
used by the AE facade.

The created document remains `DRAFT`. No approval preview, line selection, or
submit command is allowed in activation. The owner reviews and explicitly
submits the draft from the electronic approval screen.

## 3. Generic Candidate Contract

The admitted candidate may contain:

- `document_type_code` or `document_type_query`
- `company_code`
- optional `title` and `project_code`
- `field_<catalog_field_key>` for scalar controls
- `field_<key>_start` and `field_<key>_end` for `DATE_RANGE`
- `field_<key>_amount` and `field_<key>_currency_code` for `MONEY`

EOS remains authoritative for active definitions, company resolution, Project
policy, typed payload validation, and owner scope. Product code must not contain
a tenant-specific dictionary, a document-name mapping, a fixed definition ID,
or a scenario fixture.

## 4. Determinism and Replay

`document_id` and initial `revision_id` are derived from the tenant and durable
WorkIntent identity. Replaying the same WorkIntent therefore calls the existing
idempotent EOS DRAFT boundary with the same semantic command. Different content
under the same identity fails closed as an EOS conflict.

The activated WorkIntent records a hash-bound draft binding containing only the
catalog and document identities, immutable digests, state, version, content
hash, review route, and the explicit `automatic_submission=false` control.

## 5. Clarification Boundary

The following conditions stop before mutation:

- missing or ambiguous document type
- no exact active catalog definition
- multiple exact catalog matches
- inactive, retired, or unsupported aggregate type
- missing company code
- missing template-required fields
- invalid Project policy or Project Code
- candidate fields outside the selected template

These failures return the typed
`ELECTRONIC_APPROVAL_CLARIFICATION_REQUIRED` directive with a bounded
user-facing message asking for the active document type and missing values.
Private transport, endpoint, stack, and provider details remain masked.

## 6. Acceptance

1. Exact Korean display name and canonical type code converge on the same
   active definition and deterministic DRAFT command.
2. IA and menu paths call the same EOS protected DRAFT operation.
3. Replay does not create a second semantic document.
4. The activated draft remains owner-scoped and never auto-submits.
5. Ambiguous and inactive types fail before mutation and ask the user for a
   more specific request.
6. No document, tenant, Project count, or live-journey value is hardcoded in
   product activation.
7. Focused unit, AE regression, actual AE/EOS PostgreSQL, and DGX live
   convergence evidence pass before W80-CA00J.6 resumes.

## 7. Non-Goals

- replacing the catalog or electronic approval menu
- adding a new queue or database table
- auto-selecting an approval line
- auto-submitting a draft
- routing amount proposals or Project applications through the non-financial
  document aggregate
- embedding the 46-type catalog in the IA prompt

## 8. As-Built Closure

Status: COMPLETE

The installed AE intent candidate contract now uses prompt version `v15` and
admits only `GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.CREATE`. The generic domain
intent activator resolves the active EOS catalog at runtime, validates typed
template fields, derives deterministic document and revision identities, and
calls the existing protected EOS DRAFT facade. It preserves an owner-scoped,
hash-bound DRAFT receipt and never submits the document automatically.

Clarification-required failures are projected through the existing chat
boundary with a safe `422 CLARIFICATION_REQUIRED` directive. Ambiguous,
inactive, incomplete, unsupported, and schema-drift cases stop before EOS
mutation and ask for a more specific document type or missing field. Unsafe
transport and provider details remain masked.

Acceptance evidence:

- focused IA activation tests: `33 passed`
- focused prompt and persistence regression: `95 passed`
- AE Slice Gate: `7,209 passed`, `57 skipped`
- AE statement coverage: `96.36%`
- AE branch coverage: `94.50%`
- actual EOS PostgreSQL smoke: `1 passed`
- DGX exact-type candidate: PASS with canonical operation and
  `field_details`
- DGX ambiguous-type candidate: PASS with `CLARIFICATION_REQUIRED` and two
  bounded clarification questions
- admitted generation revision:
  `hf:fc694b54fb0174e0913e6adf86691ef85a4ead47`

The live receipt contains no endpoint credential, raw prompt, or provider
secret. W80-CA00J.6 may resume its authenticated Playwright and repository
closure without adding another IA-specific queue, table, or submission path.
