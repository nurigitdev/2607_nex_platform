from __future__ import annotations

from dataclasses import asdict, dataclass

AG_PLATFORM_OPERATIONS_OBSERVE_SCOPE = "platform.operations:observe"
AG_PLATFORM_OPERATIONS_CONTROL_SCOPE = "platform.operations:control"
AG_TENANT_OPERATIONS_OBSERVE_SCOPE = "tenant.operations:observe"

AG_PLATFORM_OBSERVE = "PLATFORM_OPERATIONS_OBSERVE"
AG_PLATFORM_CONTROL = "PLATFORM_OPERATIONS_CONTROL"
AG_TENANT_OBSERVE = "TENANT_OPERATIONS_OBSERVE"


@dataclass(frozen=True)
class AgOperationalRoutePolicy:
    method: str
    path: str
    authority_class: str
    required_scope: str
    mutation: bool
    tenant_binding_required: bool = False
    legacy_admin_observe_compatible: bool = False

    def to_wire(self) -> dict[str, object]:
        return asdict(self)


AG_OPERATIONAL_ROUTE_POLICIES = (
    AgOperationalRoutePolicy(
        "GET",
        "/admin/v1/readiness/services",
        AG_PLATFORM_OBSERVE,
        AG_PLATFORM_OPERATIONS_OBSERVE_SCOPE,
        False,
        legacy_admin_observe_compatible=True,
    ),
    AgOperationalRoutePolicy(
        "GET",
        "/admin/v1/readiness/providers",
        AG_PLATFORM_OBSERVE,
        AG_PLATFORM_OPERATIONS_OBSERVE_SCOPE,
        False,
        legacy_admin_observe_compatible=True,
    ),
    *(
        AgOperationalRoutePolicy(
            "GET",
            path,
            AG_PLATFORM_OBSERVE,
            AG_PLATFORM_OPERATIONS_OBSERVE_SCOPE,
            False,
            legacy_admin_observe_compatible=True,
        )
        for path in (
            "/admin/v1/observability/dashboard",
            "/admin/v1/observability/slos",
            "/admin/v1/observability/alerts",
            "/admin/v1/observability/notifications",
        )
    ),
    AgOperationalRoutePolicy(
        "POST",
        "/admin/v1/observability/alerts/{alert_id}/acknowledge",
        AG_PLATFORM_CONTROL,
        AG_PLATFORM_OPERATIONS_CONTROL_SCOPE,
        True,
    ),
    AgOperationalRoutePolicy(
        "POST",
        "/admin/v1/observability/alerts/{alert_id}/suppress",
        AG_PLATFORM_CONTROL,
        AG_PLATFORM_OPERATIONS_CONTROL_SCOPE,
        True,
    ),
    AgOperationalRoutePolicy(
        "GET",
        "/admin/v1/observability/tenants/{tenant_id}",
        AG_TENANT_OBSERVE,
        AG_TENANT_OPERATIONS_OBSERVE_SCOPE,
        False,
        tenant_binding_required=True,
        legacy_admin_observe_compatible=True,
    ),
)

_POLICY_BY_KEY = {
    (policy.method, policy.path): policy for policy in AG_OPERATIONAL_ROUTE_POLICIES
}


def operational_route_policy(method: str, path: str) -> AgOperationalRoutePolicy | None:
    return _POLICY_BY_KEY.get((method.strip().upper(), path.strip()))


def authority_scope(authority_class: str) -> str:
    scopes = {
        AG_PLATFORM_OBSERVE: AG_PLATFORM_OPERATIONS_OBSERVE_SCOPE,
        AG_PLATFORM_CONTROL: AG_PLATFORM_OPERATIONS_CONTROL_SCOPE,
        AG_TENANT_OBSERVE: AG_TENANT_OPERATIONS_OBSERVE_SCOPE,
    }
    try:
        return scopes[authority_class]
    except KeyError as exc:
        raise ValueError("AG operational authority class is invalid") from exc


def legacy_admin_observe_compatible(authority_class: str) -> bool:
    return authority_class in {AG_PLATFORM_OBSERVE, AG_TENANT_OBSERVE}


def operational_route_class(authority_class: str) -> str:
    return "ADMIN" if authority_class == AG_PLATFORM_CONTROL else "READ"
