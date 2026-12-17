# W80-CA00X.8: Installed Operational Log Operator Review And Natural-Traffic Acceptance

## Status

- Status: `COMPLETE`
- Closure date: `2026-12-18`
- Parent: `W80-CA00X`
- Branch: `codex/mybee-w80-diagnostic-logging`
- Remote provider: not required and not contacted
- New process, worker, queue, database, migration, or image: none

## Scope

This supplemental installed acceptance proves that the CA00X operational-log
plane works with naturally emitted owner-service traffic rather than inserted
log fixtures. It starts the canonical Compose profile against isolated schemas
in the eight actual owner test databases and exercises the authenticated
Platform and Tenant administration surfaces through Playwright.

The acceptance performs:

- `/health`, `/ready`, and `/version` calls for OA, AG, AE, CX, MO, WC, EOS,
  and WA under one W3C trace identity;
- explicit eight-service period search and owner-by-owner log detail review;
- correlated all-owner trace search and timeline navigation;
- MO source stop, `DEGRADED/UNAVAILABLE` projection, recovery, and
  `AVAILABLE` restoration;
- Tenant-safe status projection and direct raw-log/API route denial;
- complete installed service restart and post-restart trace restoration; and
- numbered Playwright evidence plus zero-residue cleanup.

No log row is inserted by the runner. The acceptance uses only log entries
emitted by the installed HTTP middleware in response to the low-risk calls.

## Installed Topology Reconciliation

The first protected executions exposed two canonical deployment gaps:

1. `nex-wa` had a Traefik route but was not explicitly included in the CA00X.8
   installed service set, producing a `502` response for WA natural traffic.
2. AG had signed WC/EOS/WA token references but did not inherit their canonical
   base URLs. The shared resolver therefore selected container-local
   `127.0.0.1` defaults and projected all three sources as transport failures.

The installed boundary now:

- starts `nex-wa` as an explicit owner API for this acceptance;
- publishes `wa.nex-staging.test` on the canonical service network; and
- binds AG to the canonical common endpoint environment while preserving its
  existing signed service-token references.

These changes add no process or queue. They make the existing eight-owner API
aggregation composition complete.

## Redaction And Authorization

The runner adds a private canary to otherwise safe `/version` query parameters.
The common HTTP middleware records route templates and never records query
values or bodies. Acceptance rejects the canary, administrator passwords,
credential URLs, bearer values, and secret-file paths in the aggregate result.
Redacted field names may remain in `redacted_attribute_keys` as audit evidence.

The authenticated Tenant Administrator receives only the Tenant-safe
projection. Direct access to the Platform raw-log facade is denied with the
existing AE insufficient-scope contract (`401`; `403` is also admitted by the
acceptance). The Platform administration route itself redirects the Tenant
Administrator to the workspace.

## Verification

Focused source, deployment, shared logging, AE facade, and WA regression suites
passed. The final installed execution passed with:

- eight actual PostgreSQL test databases and isolated schemas;
- `24` natural HTTP calls, all returning `200`;
- all eight log sources `AVAILABLE` before and after the controlled MO outage;
- one source visibly degraded during the outage and restored afterward;
- Platform period search, owner detail, all-owner trace, and timeline checks;
- Tenant-safe projection and raw-log denial;
- complete restart and post-restart projection restoration;
- `15` numbered Playwright screenshots;
- `provider_contacted=false` and `database_mutation_added=false`; and
- `zero_residue=true`.

Installed receipt:

```text
reports/deployment/mybee-w80-ca00x8-operational-log-review.json
```

Playwright evidence:

```text
reports/mybee/w80-ca00x8-operational-log-review/
```

The evidence sequence is `001_all_owner_period_search.png` through
`015_post_restart_trace.png`, including one detail view for each owner,
cross-service trace, MO degradation/recovery, and Tenant-safe denial states.

## Exit Decision

`W80-CA00X.8` is complete. The installed operations surface now has protected
evidence that all eight owner services can emit, expose, aggregate, correlate,
degrade, recover, and restore naturally generated operational logs while
preserving Platform/Tenant authority separation and sensitive-data redaction.
