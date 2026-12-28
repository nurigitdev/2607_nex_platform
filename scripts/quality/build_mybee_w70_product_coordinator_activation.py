#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for source in (
    ROOT / "services/_shared",
    ROOT / "services/nex-ae-api",
    ROOT / "domains/mybee",
):
    sys.path.insert(0, str(source))

from nex_ae_api.accounting_allocation_product_coordinator import (
    build_accounting_allocation_activation_documents,
)
from nex_ae_api.product_capabilities import load_product_capability_registry
from nex_ae_api.product_coordinator_activation import (
    build_product_coordinator_activation_documents,
)

CANONICAL_PRODUCT_CAPABILITY_REGISTRY = (
    ROOT / "deployment/environments/ae-product-capability-registry.mybee-m1.v16.json"
)
DEFAULT_ACTIVATION_PATH = (
    ROOT / "deployment/locks/ae-mybee-m1-product-coordinator-activation.v16.json"
)
DEFAULT_ROLLBACK_PATH = (
    ROOT / "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v16.json"
)
CURRENT_ACCOUNTING_ALLOCATION_ACTIVATION_PATH = (
    ROOT / "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v10.json"
)
CURRENT_ACCOUNTING_ALLOCATION_ROLLBACK_PATH = (
    ROOT / "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v10.json"
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--registry",
        type=Path,
        default=CANONICAL_PRODUCT_CAPABILITY_REGISTRY,
    )
    parser.add_argument("--release-version", type=int, default=13)
    parser.add_argument(
        "--activation-output", type=Path, default=DEFAULT_ACTIVATION_PATH
    )
    parser.add_argument("--rollback-output", type=Path, default=DEFAULT_ROLLBACK_PATH)
    args = parser.parse_args(argv)
    capabilities = load_product_capability_registry(
        {"NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": str(args.registry)}
    )
    activation, rollback = build_product_coordinator_activation_documents(
        product_capabilities=capabilities,
        repository_root=ROOT,
        release_version=args.release_version,
    )
    allocation_activation, allocation_rollback = (
        build_accounting_allocation_activation_documents(
            product_capabilities=capabilities
        )
    )
    for path, value in (
        (args.activation_output, activation),
        (args.rollback_output, rollback),
        (
            CURRENT_ACCOUNTING_ALLOCATION_ACTIVATION_PATH,
            allocation_activation,
        ),
        (
            CURRENT_ACCOUNTING_ALLOCATION_ROLLBACK_PATH,
            allocation_rollback,
        ),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if json.loads(path.read_text(encoding="utf-8")) != value:
                raise ValueError("Refusing to rewrite immutable coordinator lock")
            continue
        path.write_text(
            json.dumps(value, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    print(
        "product_coordinator_activation=pass "
        f"activation_hash={activation['content_hash']} "
        f"rollback_hash={rollback['content_hash']} "
        "allocation_activation_hash="
        f"{allocation_activation['content_hash']} "
        f"allocation_rollback_hash={allocation_rollback['content_hash']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
