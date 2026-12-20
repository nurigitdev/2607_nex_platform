# W80-CA00Y-B.1 Source, Operation, And Submission-Time Reconciliation

**Status:** CLOSED

**Date:** 2026-12-20

## Scope

This Slice reconciles Stage-A organization history, the active temporal
Project/P&L release, owner-only proposal and Voucher APIs, revision-scoped
approval cases, OA actions, and installed runtime truth before organization
scope is activated.

It adds no business route, NSL source, capability, worker, queue, process, or
remote-provider dependency.

## Source-Backed Findings

- Registry version 12 and runtime activation v10 expose the same active
  Project/P&L temporal capabilities.
- `BUSINESS.PROPOSAL.LIST/GET` exists as an owner-only EOS API and is not an
  active NSL READ capability.
- `FINANCE.VOUCHER_PRE_SUBMISSION.LIST/GET` is an owner-only workflow-stage API.
- Canonical lifecycle `FINANCE.VOUCHER.LIST/GET` is absent.
- `eos_business_proposal.submitted_at` is a current aggregate field and can be
  replaced after correction and resubmission. It is not complete historical
  submission authority.
- Proposal submission attempts are preserved by `eos_scoped_approval_case`
  rows with purpose `DOCUMENT_SIGNOFF`, revision-scoped subject identity,
  requester, and `created_at`.
- Voucher accounting-submission attempts use the same table with purpose
  `ACCOUNTING_POSTING` and subject prefix `eos.voucher-candidate:`.
- Candidate `created_at` and `updated_at` are not accounting-submission times.
- The scoped approval table has state-oriented indexes but no requester/time
  ordered index for bounded organization queries.

## Frozen Decision

The machine-readable authority is
`domains/mybee/config/organization_history/w80_ca00yb_organization_scoped_read_contract.v1.json`.

The decision is:

1. keep all current owner-only compatibility APIs;
2. activate eight canonical READ operations through versioned contracts;
3. use revision-scoped approval-case `created_at` as proposal/Voucher submission
   attempt time;
4. add no submission column or business table;
5. admit one focused EOS index migration over tenant, purpose, requester,
   created time, and case identity;
6. preserve fresh current OA and leadership authorization;
7. require set-based owner queries and opaque cursor pagination; and
8. add no process, worker, queue, image, WRITE activation, or NSL runtime
   change.

## Verification

The executable audit verifies eight operation states, installed
registry/activation parity, Stage-A point evidence, proposal/Voucher owner
routes, revision-scoped submission authority, absent lifecycle Voucher READ,
bounded selectors, dual-time authorization, set-based query rules, migration
fit, and unchanged runtime topology.

```text
mybee_w80_ca00yb1_source_operation_reconciliation=pass operations=8 eos_head=2580_eos_organization_history_writer_guard oa_head=2560_oa_administrative_session_authority issues=0
```

## Decision

`W80-CA00Y-B.1` is closed. `W80-CA00Y-B.2` may add the organization scope
selector, deterministic interval resolver, and aggregate receipt on top of the
existing Stage-A history without adding another organization source of truth.
