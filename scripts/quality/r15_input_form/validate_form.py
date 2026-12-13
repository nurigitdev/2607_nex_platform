"""Validate the R15 information handoff from stdin without resolving references.

Accept one UTF-8 YAML/JSON mapping of the documented string fields. Emit only
fixed field names and findings as UTF-8/LF JSON. No input values are returned.
This is a form check, never production admission or operating acceptance.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from urllib.parse import unquote

import yaml
from yaml import events, nodes

MAX_INPUT_BYTES = 32_768
MAX_VALUE_BYTES = 2_048
FIELDS = (
    "tenant_id",
    "tenant_authority_ref",
    "protected_config_ref",
    "deployment_ref",
    "execution_principal_ref",
    "read_cases_ref",
    "operator_ref",
    "requested_window_kst",
)
REQUIRED = frozenset(("tenant_id", "protected_config_ref"))
STRING_TAG = "tag:yaml.org,2002:str"
OPERATING_STATUS = {
    "r15_s02": "INCOMPLETE",
    "r15_s03": "OPERATING_ACCEPTANCE_DEFERRED",
    "r15_s04": "NOT_READY",
}
# Known credential markers, based on Core data_protection.py, plus URI userinfo.
# The URI scheme "secret://" is a reference, not a secret assignment. This
# screen is deliberately not claimed to identify arbitrary unlabelled secrets.
LABEL = (
    r"access[_-]?key|access[_-]?token|api[_-]?key|authorization|"
    r"client[_-]?secret|cookie|credentials?|id[_-]?token|password|passwd|"
    r"private[_-]?key|pwd|refresh[_-]?token|secret|session[_-]?token|token"
)
ASSIGNMENT = re.compile(
    rf"(?i)\b(?:{LABEL})\b\s*(?:=|:(?!//))\s*[^\s,;\]}}]+"
)
AUTH = re.compile(r"(?i)\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+")
PRIVATE_KEY = re.compile(r"-----BEGIN(?: [A-Z0-9]+)* PRIVATE KEY-----")
JWT = re.compile(
    r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]+\."
    r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(?![A-Za-z0-9_-])"
)
USERINFO = re.compile(r"(?i)[a-z][a-z0-9+.-]*://[^/\s?#]*@")
PLACEHOLDER = re.compile(r"<[^<>]*>|\{\{[^{}]*\}\}")


class FormError(Exception):
    """A controlled finding containing no supplied text."""

    def __init__(self, code: str, path: str = "$"):
        self.code = code
        self.path = path


def credential_marker(text: str) -> bool:
    """Inspect bounded strings only; percent decoding never resolves a URI."""
    for _ in range(5):
        if any(pattern.search(text) for pattern in (
            ASSIGNMENT, AUTH, PRIVATE_KEY, JWT, USERINFO,
        )):
            return True
        try:
            decoded = unquote(text, encoding="utf-8", errors="strict")
        except UnicodeError:
            raise FormError("INVALID_TEXT_ESCAPE") from None
        if decoded == text:
            return False
        text = decoded
    raise FormError("TEXT_ESCAPE_LIMIT")


def flat_mapping(text: str) -> list[tuple[nodes.ScalarNode, nodes.ScalarNode]]:
    """Preflight events before composing: no aliases, nesting, tags or objects."""
    try:
        stream = iter(yaml.parse(text, Loader=yaml.SafeLoader))
        def take(kind):
            event = next(stream)
            if not isinstance(event, kind):
                raise FormError("SINGLE_FLAT_MAPPING_REQUIRED")
            if getattr(event, "anchor", None) or getattr(event, "tag", None):
                raise FormError("YAML_REFERENCE_OR_TAG_FORBIDDEN")
            return event

        take(events.StreamStartEvent)
        start = take(events.DocumentStartEvent)
        if start.version is not None or start.tags:
            raise FormError("YAML_DIRECTIVE_FORBIDDEN")
        take(events.MappingStartEvent)
        scalar_count = 0
        while True:
            event = next(stream)
            if isinstance(event, events.MappingEndEvent):
                break
            if isinstance(event, events.AliasEvent):
                raise FormError("YAML_REFERENCE_OR_TAG_FORBIDDEN")
            if not isinstance(event, events.ScalarEvent):
                raise FormError("SINGLE_FLAT_MAPPING_REQUIRED")
            if event.anchor or event.tag:
                raise FormError("YAML_REFERENCE_OR_TAG_FORBIDDEN")
            scalar_count += 1
            if scalar_count > 2 * len(FIELDS):
                raise FormError("FIELD_COUNT_LIMIT")
        take(events.DocumentEndEvent)
        take(events.StreamEndEvent)
        # compose creates representation nodes only; no YAML constructors run.
        root = yaml.compose(text, Loader=yaml.SafeLoader)
        return [(key, value) for key, value in root.value]
    except FormError:
        raise
    except (yaml.YAMLError, StopIteration, UnicodeError, RecursionError):
        raise FormError("INVALID_YAML_OR_JSON") from None


def report(status: str, findings: list[dict], present=()) -> dict:
    return {
        "format": "NEX-R15-OPERATING-INPUT-FORM-REVIEW",
        "schema_version": "1.0",
        "form_status": status,
        "findings": sorted(findings, key=lambda item: (item["path"], item["code"])),
        "provided_fields": sorted(present),
        "optional_fields_not_provided": sorted(set(FIELDS) - REQUIRED - set(present)),
        "operating_status": dict(OPERATING_STATUS),
        "production_authorization": False,
        "acceptance_status_changed": False,
        "operating_references_resolved": False,
        "operating_identity_verified": False,
        "network_verification_performed": False,
        "configuration_changed": False,
        "input_values_returned": False,
        "operating_checks_still_required": [
            "ACTUAL_TENANT_AND_AUTHORITY",
            "PROTECTED_CONFIGURATION_AND_DEPLOYMENT",
            "CURRENT_EXECUTION_AND_REPLAY_PERMISSIONS",
            "ADMISSION_PACKAGE_AND_CONTRACT_BINDING",
            "WINDOW_CASES_BUDGET_AND_WATCH_CRITERIA",
            "DURABLE_STORAGE_RETENTION_AND_ROLLBACK",
            "BOUNDED_OPERATING_ACCEPTANCE",
        ],
    }


def validate(raw: bytes) -> dict:
    """Check only the supplied information form; perform no I/O."""
    try:
        if type(raw) is not bytes or not 0 < len(raw) <= MAX_INPUT_BYTES:
            raise FormError("INPUT_BYTES_LIMIT")
        try:
            text = raw.decode("utf-8")
        except UnicodeError:
            raise FormError("INVALID_UTF8") from None
        if credential_marker(text):
            raise FormError("CREDENTIAL_MARKER_FORBIDDEN")
        pairs = flat_mapping(text)
        present = set()
        findings = []
        incomplete = False
        for key, value in pairs:
            if key.tag != STRING_TAG or key.value not in FIELDS:
                raise FormError("UNKNOWN_FIELD")
            path = "$." + key.value
            if key.value in present:
                raise FormError("DUPLICATE_FIELD", path)
            present.add(key.value)
            if value.tag != STRING_TAG:
                raise FormError("STRING_VALUE_REQUIRED", path)
            text = value.value
            if any(unicodedata.category(char) in ("Cc", "Cf", "Cs") for char in text):
                raise FormError("CONTROL_CHARACTER_FORBIDDEN", path)
            if len(text.encode("utf-8")) > MAX_VALUE_BYTES:
                raise FormError("VALUE_BYTES_LIMIT", path)
            if credential_marker(text):
                raise FormError("CREDENTIAL_MARKER_FORBIDDEN", path)
            if not text.strip():
                findings.append({"path": path, "code": "EMPTY_FIELD"})
                incomplete = True
            elif PLACEHOLDER.search(text) or text.strip().upper() in (
                "TBD", "TODO", "CHANGEME", "REPLACE_ME", "미정",
            ):
                findings.append({"path": path, "code": "UNFILLED_PLACEHOLDER"})
                incomplete = True
        for missing in sorted(REQUIRED - present):
            findings.append({"path": "$." + missing, "code": "MISSING_REQUIRED_FIELD"})
            incomplete = True
        return report("INCOMPLETE" if incomplete else "FORMAT_VALID", findings, present)
    except FormError as error:
        return report("INVALID", [{"path": error.path, "code": error.code}])


def canonical(result: dict) -> bytes:
    return json.dumps(
        result, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8") + b"\n"


def main(argv=None, *, source=None, destination=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    source = sys.stdin.buffer if source is None else source
    destination = sys.stdout.buffer if destination is None else destination
    if args in (["--help"], ["-h"]):
        output = (__doc__ + "\n").encode("utf-8")
        code = 0
    elif args:
        output = canonical(report("ERROR", [{"path": "$", "code": "CLI_USAGE_ERROR"}]))
        code = 2
    else:
        try:
            raw = source.read(MAX_INPUT_BYTES + 1)
        except OSError:
            result = report("ERROR", [{"path": "$", "code": "INPUT_READ_ERROR"}])
            code = 2
        else:
            result = validate(raw)
            code = 0 if result["form_status"] == "FORMAT_VALID" else 1
        output = canonical(result)
    try:
        destination.write(output)
    except OSError:
        return 2
    return code


if __name__ == "__main__":
    raise SystemExit(main())
