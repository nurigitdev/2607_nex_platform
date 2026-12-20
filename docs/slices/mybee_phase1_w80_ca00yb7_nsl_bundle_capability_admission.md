# W80-CA00Y-B.7 NSL Bundle And Capability Admission

## Status

- Slice: `W80-CA00Y-B.7`
- Status: `IMPLEMENTED_VERIFIED`
- Owners: NeX-AE runtime, NeX-EOS owner contracts, D04/D12 Skill packs
- Remote provider required: no
- Database migration required: no

## Product Boundary

- The existing AE Runtime worker, EOS API process, product coordinator, and
  accounting allocation coordinator remain the execution topology. No process,
  queue, or database table was added.
- The owner-service operation handlers implemented in `.3` through `.6` are
  reached through signed NSL READ Skills. WC is not used as a READ queue.
- Current OA authority and hash-bound organization observation receipts remain
  owner-service inputs. Historical leadership never becomes a current grant.
- Existing self-scoped Project and P&L callers remain compatible. Their Skills
  were versioned only because the organization selector extends the contract.

## Admitted Operations

| Pack | Operation | Skill version |
| --- | --- | --- |
| D12 | `PROJECT.PROJECT.LIST` | `3.0.0` |
| D12 | `PROJECT.PROJECT.GET` | `3.0.0` |
| D12 | `BUSINESS.PROPOSAL.LIST` | `2.0.0` |
| D12 | `BUSINESS.PROPOSAL.GET` | `2.0.0` |
| D04 | `FINANCE.PROJECT_PNL.LIST` | `2.0.0` |
| D04 | `FINANCE.PROJECT_PNL.GET` | `3.0.0` |
| D04 | `FINANCE.VOUCHER.LIST` | `1.0.0` |
| D04 | `FINANCE.VOUCHER.GET` | `1.0.0` |

Proposal LIST/GET use `2.0.0` because organization-scoped discovery extends the
pre-existing owner-only v1 API. Voucher LIST/GET are the first canonical
business Voucher read contracts and therefore start at `1.0.0`.

## Immutable Release Set

- Signed package: `mybee-w80-ca00yb-organization-reads.v10.nsp`
- Signed release: `ae-mybee-m1-signed-skill-checkpoint.v10.json`
- Tool catalog: `tool_catalog.v8.json`
- Product registry: `ae-product-capability-registry.mybee-m1.v11.json`,
  registry version `13`
- Runtime admission/activation: `v11`
- Product coordinator activation/rollback: `v11`
- Accounting allocation coordinator activation/rollback: `v5`
- Organization READ rollback receipt:
  `ae-mybee-w80-ca00yb7-organization-read-rollback.v1.json`

The release contains 18 total capabilities. Rollback removes the four new
Proposal/Voucher operations and restores the previous Project and P&L Skill
versions without changing historical artifacts.

## Deployment Admission

- Canonical Compose binds the AE API and AE Runtime worker to the same signed
  release, registry, runtime admission, activation, coordinator locks, and tool
  catalog.
- The canonical AE image and generic Python service image use the same paths.
- OCI context inventories contain the active release and its rollback target.
- Historical releases remain packaged only as immutable rollback evidence.
- No demo, Golden A, tenant-specific, Project-specific, or business fixture
  value was introduced.

## Verification

- Artifact and release builders reproduce their immutable hashes.
- Loader and verified product catalog select all 18 exact Skills.
- Strict adapters preserve tenant/subject headers, typed selectors, result
  hashes, and fail closed on stale or tampered authority.
- OpenAPI and JSON schemas parse successfully; Ruff and diff checks pass.
- New `.7` regression: `18 passed`.
- Combined historical W80 activation, OCI, deployment audit, and `.7`
  regression: `206 passed`.

## Handoff

`W80-CA00Y-B.8` may now add AE facade, IA intent and clarification profiles,
and owner-scoped result projection. It must consume this exact release and
must not bypass the canonical owner-service handlers.
