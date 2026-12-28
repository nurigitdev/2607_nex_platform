#!/usr/bin/env python3
"""Regenerate only the additive historical source/receipt contract surfaces."""

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / "services/_shared"),
    *(str(p) for p in (ROOT / "services").iterdir() if p.is_dir()),
]

from fastapi import FastAPI
from nex_ae_api.organization_history_admission_facade import (
    register_organization_history_admission_facade,
)
from nex_eos.hr_workforce_api import register_hr_workforce_routes
from nex_eos.organization_history_admission_api import (
    register_organization_history_admission_routes,
)
from nex_runtime.hr_historical_authority_contracts import HrHistoricalRosterAuthority
from nex_runtime.organization_history_contracts import OrganizationHistoryInputV2


def _member(node, key):
    return next(value for name, value in node.value if name.value == key)


def project_contract(text, live):
    """Use parsed YAML locations so unrelated canonical formatting is retained."""
    tree, original = yaml.compose(text), yaml.safe_load(text)
    lines = text.splitlines(keepends=True)
    schema_node = _member(_member(tree, "components"), "schemas")
    changes = []
    additions = {}
    for name, schema in live["components"]["schemas"].items():
        current = original["components"]["schemas"].get(name)
        if current == schema:
            continue
        if current is None:
            additions[name] = schema
            continue
        key, value = next((k, v) for k, v in schema_node.value if k.value == name)
        changes.append(
            (key.start_mark.line, value.end_mark.line, _indent({name: schema}, 4))
        )
    if additions:
        changes.append(
            (
                schema_node.end_mark.line,
                schema_node.end_mark.line,
                _indent(additions, 4),
            )
        )
    paths = _member(tree, "paths")
    for path, methods in live["paths"].items():
        for method, operation in methods.items():
            if path not in original["paths"]:
                raise ValueError("H.3 cannot introduce an unrelated API route")
            canonical = original["paths"][path][method]
            old = (
                canonical.get("responses", {})
                .get("200", {})
                .get("content", {})
                .get("application/json", {})
                .get("schema")
            )
            new = (
                operation.get("responses", {})
                .get("200", {})
                .get("content", {})
                .get("application/json", {})
                .get("schema")
            )
            if old == new or new is None:
                continue
            node = _member(
                _member(
                    _member(
                        _member(
                            _member(_member(_member(paths, path), method), "responses"),
                            "200",
                        ),
                        "content",
                    ),
                    "application/json",
                ),
                "schema",
            )
            key_line = node.start_mark.line - 1
            if lines[key_line].strip() != "schema:":
                raise ValueError("Expected block response schema")
            changes.append(
                (
                    key_line,
                    node.end_mark.line,
                    _indent(
                        {"schema": new},
                        len(lines[key_line]) - len(lines[key_line].lstrip()),
                    ),
                )
            )
    for start, end, replacement in sorted(changes, reverse=True):
        lines[start:end] = replacement.splitlines(keepends=True)
    result = "".join(lines)
    yaml.safe_load(result)
    return result


def _indent(value, width):
    return "".join(
        " " * width + line if line.strip() else line
        for line in yaml.safe_dump(
            value, sort_keys=False, allow_unicode=True, width=1000
        ).splitlines(keepends=True)
    )


def contracts():
    result = {}
    for owner, register in (
        ("nex-ae-api", register_organization_history_admission_facade),
        ("nex-eos", register_organization_history_admission_routes),
    ):
        app = FastAPI()
        register(app)
        if owner == "nex-eos":
            register_hr_workforce_routes(app)
        path = ROOT / f"contracts/openapi/{owner}.openapi.yaml"
        result[path] = project_contract(path.read_text(), app.openapi())
    for name, model in (
        ("organization_history_input.v2", OrganizationHistoryInputV2),
        ("hr_historical_roster_authority.v2", HrHistoricalRosterAuthority),
    ):
        path = ROOT / f"contracts/schemas/service/nex_eos/{name}.schema.json"
        schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": f"https://nex.example/contracts/nex_eos/{name}.schema.json",
            **model.model_json_schema(),
        }
        result[path] = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    for path, value in contracts().items():
        if args.write:
            path.write_text(value)
        elif not path.is_file() or path.read_text() != value:
            raise ValueError(
                "Historical contract drift: " + str(path.relative_to(ROOT))
            )
    print("mybee_w80_ca00za9h3_history_contracts=pass")


if __name__ == "__main__":
    main()
