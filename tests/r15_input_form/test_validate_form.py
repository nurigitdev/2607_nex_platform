"""Boundary and refusal tests for the offline information-form validator."""
import ast
import builtins
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest

from r15_input_form import validate_form as m

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/quality/r15_input_form/validate_form.py"
FORM = {"tenant_id": "SYNTHETIC-TENANT", "protected_config_ref": "vault://synthetic/config"}


def check(values=FORM):
    return m.validate(json.dumps(values, ensure_ascii=True).encode())


def held(result):
    assert result["operating_status"] == {
        "r15_s02": "INCOMPLETE", "r15_s03": "OPERATING_ACCEPTANCE_DEFERRED",
        "r15_s04": "NOT_READY",
    }
    for key in ("production_authorization", "acceptance_status_changed",
                "operating_references_resolved", "operating_identity_verified",
                "network_verification_performed", "configuration_changed",
                "input_values_returned"):
        assert result[key] is False
    assert len(result["operating_checks_still_required"]) == 7
    assert b"SYNTHETIC-TENANT" not in m.canonical(result)
    assert b"vault://" not in m.canonical(result)


def test_minimum_fields_are_format_valid_without_operating_acceptance():
    result = check();held(result)
    assert result["form_status"] == "FORMAT_VALID" and result["findings"] == []
    assert len(result["optional_fields_not_provided"]) == 6
    full = {name: "opaque-reference" for name in m.FIELDS}
    result = check(full);held(result)
    assert result["form_status"] == "FORMAT_VALID" and result["optional_fields_not_provided"] == []


@pytest.mark.parametrize("raw", [
    b"tenant_id: SYNTHETIC-TENANT\nprotected_config_ref: vault://synthetic/config\n",
    b"---\ntenant_id: 'SYNTHETIC-TENANT'\nprotected_config_ref: 'vault://synthetic/config'\n...\n",
    b"\xef\xbb\xbftenant_id: SYNTHETIC-TENANT\r\nprotected_config_ref: vault://synthetic/config\r\n",
    b'{"protected_config_ref":"vault://synthetic/config","tenant_id":"SYNTHETIC-TENANT"}',
])
def test_yaml_json_order_comments_and_line_endings_have_identical_results(raw):
    result = m.validate(raw)
    assert m.canonical(result) == m.canonical(check())
    held(result)


@pytest.mark.parametrize("ref", [
    "/not-mounted/protected/config.yaml", r"C:\NotMounted\production.yaml",
    "vault://not-connected/config", "secret://not-connected/config",
    "env://NEX_PROTECTED_CONFIG", "registry:synthetic/principal",
    "https://invalid.example/config?revision=4", "외부설정:보호된참조",
])
def test_references_are_opaque_strings_without_existence_or_authority_claims(ref, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("validator attempted I/O or reference resolution")
    for target, attribute in ((builtins, "open"), (os, "open"), (os.path, "exists"),
                              (Path, "resolve"), (socket, "socket"),
                              (socket, "getaddrinfo"), (subprocess, "run")):
        monkeypatch.setattr(target, attribute, forbidden)
    result = check({**FORM, "protected_config_ref": ref})
    assert result["form_status"] == "FORMAT_VALID";held(result)


def test_tenant_and_window_remain_unverified_information_not_new_runtime_policy():
    values = {**FORM, "tenant_id": "VO00",
              "requested_window_kst": "희망 시각은 담당자와 확인 (+09:00)"}
    result = check(values);held(result)
    assert result["form_status"] == "FORMAT_VALID"
    assert "VO00" not in m.canonical(result).decode()


@pytest.mark.parametrize("values,missing", [
    ({}, 2), ({"tenant_id": "synthetic"}, 1),
    ({"protected_config_ref": "vault://synthetic/config"}, 1),
])
def test_missing_required_fields_cannot_pass(values, missing):
    result = check(values);held(result)
    assert result["form_status"] == "INCOMPLETE"
    assert len(result["findings"]) == missing
    assert all(v["code"] == "MISSING_REQUIRED_FIELD" for v in result["findings"])


@pytest.mark.parametrize("count", [0, 1, 7, 8, 9])
def test_field_collection_boundaries(count):
    values = {field: "opaque" for field in m.FIELDS[:count]}
    if count > len(m.FIELDS):
        values["unrecognised"] = "opaque"
    result = check(values);held(result)
    expected = "INCOMPLETE" if count < 2 else "INVALID" if count > 8 else "FORMAT_VALID"
    assert result["form_status"] == expected


@pytest.mark.parametrize("value,code", [
    ("", "EMPTY_FIELD"), ("   ", "EMPTY_FIELD"),
    ("<실제 운영 tenant ID>", "UNFILLED_PLACEHOLDER"),
    ("prefix/<reference>", "UNFILLED_PLACEHOLDER"),
    ("{{reference}}", "UNFILLED_PLACEHOLDER"),
    ("TBD", "UNFILLED_PLACEHOLDER"), ("todo", "UNFILLED_PLACEHOLDER"),
    ("CHANGEME", "UNFILLED_PLACEHOLDER"), ("REPLACE_ME", "UNFILLED_PLACEHOLDER"),
    ("미정", "UNFILLED_PLACEHOLDER"),
])
def test_unfilled_required_and_optional_fields_remain_incomplete(value, code):
    for field in ("tenant_id", "operator_ref"):
        result = check({**FORM, field: value});held(result)
        assert result["form_status"] == "INCOMPLETE"
        assert {"code": code, "path": "$." + field} in result["findings"]


@pytest.mark.parametrize("value", [None, True, False, 1, 1.5, [], {}])
def test_non_string_values_and_nested_containers_are_invalid(value):
    result = check({**FORM, "tenant_id": value});held(result)
    assert result["form_status"] == "INVALID"


@pytest.mark.parametrize("raw", [
    b"", b"\xff", b"\0", b"x", b"[]", b"literal", b"null", b"true", b"42",
    b"tenant_id: [unfinished", b"? [complex, key]\n: value",
    b"{tenant_id: a, tenant_id: b}", b"{tenant_id: a, unknown: x}",
    b"{tenant_id: a, TENANT_ID: b}", b"{42: x}",
    b"tenant_id: a\n---\nprotected_config_ref: b",
    b"%YAML 1.1\n---\ntenant_id: a",
    b"%TAG !s! tag:example.com,2026:\n---\ntenant_id: a",
    b"tenant_id: &ref a\nprotected_config_ref: *ref",
    b"tenant_id: *ref", b"&root {tenant_id: a}",
    b"tenant_id: !!str a", b"!!map {tenant_id: a}",
    b"tenant_id: !!python/object/apply:os.system ['unused']",
    b"<<: {tenant_id: a}", b'{"tenant_id":.nan}', b'tenant_id: .inf',
    b"tenant_id: 2026-12-13",
])
def test_malformed_ambiguous_or_executable_input_is_rejected_safely(raw):
    result = m.validate(raw);held(result)
    assert result["form_status"] == "INVALID"


def test_unknown_field_names_and_parser_errors_never_echo_supplied_text():
    for raw in (b'"PRIVATE-UNTRUSTED-FIELD": "PRIVATE-UNTRUSTED-VALUE"',
                b'tenant_id: "PRIVATE-UNTRUSTED-VALUE'):
        result = m.validate(raw);wire = m.canonical(result);held(result)
        assert result["form_status"] == "INVALID" and b"PRIVATE-UNTRUSTED" not in wire
        assert result["findings"][0]["path"] == "$"


@pytest.mark.parametrize("field", ["production_authorization", "r15_s02", "operations", "max_new_jobs"])
def test_input_cannot_change_operating_state_or_execution_limits(field):
    result = check({**FORM, field: "ENABLE"});held(result)
    assert result["form_status"] == "INVALID"
    assert result["findings"] == [{"path": "$", "code": "UNKNOWN_FIELD"}]


@pytest.mark.parametrize("value", [
    "Bearer synthetic-sensitive-token", "Basic c3ludGhldGlj",
    "password=synthetic-sensitive-token", "api_key:synthetic-sensitive-token",
    "authorization=synthetic-sensitive-token", "refresh-token=synthetic-sensitive-token",
    "https://user:synthetic-sensitive-token@invalid.example/config",
    "postgresql://user@invalid.example/db",
    "https://invalid.example/config?api_key=synthetic-sensitive-token",
    "https://invalid.example/config?api%5Fkey=synthetic-sensitive-token",
    "Bearer%20synthetic-sensitive-token",
    "Bearer%2520synthetic-sensitive-token",
    "https%3A%2F%2Fuser%3Asynthetic-sensitive-token%40invalid.example",
    "-----BEGIN RSA PRIVATE KEY-----",
    "eyJhbGciOiJub25lIn0.c3ludGhldGlj.c2lnbmF0dXJl",
])
def test_known_credential_markers_and_uri_secrets_are_rejected_without_disclosure(value):
    result = check({**FORM, "protected_config_ref": value});held(result)
    assert result["form_status"] == "INVALID"
    assert b"synthetic-sensitive-token" not in m.canonical(result)
    assert result["findings"][0]["code"] == "CREDENTIAL_MARKER_FORBIDDEN"


def test_comments_and_decoded_yaml_escapes_are_screened():
    raw = b"tenant_id: a\nprotected_config_ref: vault://x\n# Bearer synthetic-sensitive-token"
    assert m.validate(raw)["form_status"] == "INVALID"
    raw = b'tenant_id: a\nprotected_config_ref: "\\x42earer synthetic-sensitive-token"'
    result = m.validate(raw)
    assert result["findings"] == [
        {"path": "$.protected_config_ref", "code": "CREDENTIAL_MARKER_FORBIDDEN"}]


@pytest.mark.parametrize("value", ["bad\nline", "bad\tline", "bad\x00value",
                                   "bad\u202evalue", "bad\ud800value", "bad\x7fvalue"])
def test_control_characters_and_surrogates_have_safe_errors(value):
    result = check({**FORM, "tenant_id": value});held(result)
    assert result["form_status"] == "INVALID"


@pytest.mark.parametrize("size", [0, 1, m.MAX_VALUE_BYTES - 1, m.MAX_VALUE_BYTES, m.MAX_VALUE_BYTES + 1])
def test_value_size_boundaries(size):
    result = check({**FORM, "tenant_id": "x" * size});held(result)
    expected = "INCOMPLETE" if size == 0 else "FORMAT_VALID" if size <= m.MAX_VALUE_BYTES else "INVALID"
    assert result["form_status"] == expected


def test_value_limit_counts_utf8_bytes_not_characters():
    assert check({**FORM, "tenant_id": "가" * 682})["form_status"] == "FORMAT_VALID"
    result = check({**FORM, "tenant_id": "가" * 683})
    assert result["findings"][0]["code"] == "VALUE_BYTES_LIMIT"


@pytest.mark.parametrize("size", [m.MAX_INPUT_BYTES - 1, m.MAX_INPUT_BYTES, m.MAX_INPUT_BYTES + 1])
def test_input_size_boundaries_include_whitespace(size):
    raw = json.dumps(FORM).encode();raw += b" " * (size - len(raw))
    result = m.validate(raw);held(result)
    assert result["form_status"] == ("FORMAT_VALID" if size <= m.MAX_INPUT_BYTES else "INVALID")


def test_mapping_field_count_limit_and_deep_nesting_are_bounded():
    raw = ("{" + ",".join(f"k{i}: v" for i in range(9)) + "}").encode()
    assert m.validate(raw)["findings"][0]["code"] == "FIELD_COUNT_LIMIT"
    raw = b"tenant_id: " + b"[" * 5000 + b"x" + b"]" * 5000
    assert m.validate(raw)["findings"][0]["code"] == "SINGLE_FLAT_MAPPING_REQUIRED"
    assert m.validate("not bytes")["form_status"] == "INVALID"


def test_percent_escape_limits_are_bounded_and_invalid_utf8_is_safe():
    assert check({**FORM, "tenant_id": "%FF"})["form_status"] == "INVALID"
    assert check({**FORM, "tenant_id": "%252525252541"})["form_status"] == "INVALID"
    assert check({**FORM, "tenant_id": "%41"})["form_status"] == "FORMAT_VALID"


def test_documented_fixture_is_information_only():
    result = m.validate((ROOT / "tests/r15_input_form/fixtures/synthetic.yaml").read_bytes())
    held(result);assert result["form_status"] == "FORMAT_VALID"
    assert result["provided_fields"] == sorted(m.FIELDS)


def test_main_reads_bounded_stdin_and_writes_one_json_without_opening_any_path(monkeypatch):
    def forbidden(*args, **kwargs):pytest.fail("unexpected filesystem access")
    monkeypatch.setattr(builtins, "open", forbidden)
    class Source:
        def read(self, count):
            assert count == m.MAX_INPUT_BYTES + 1
            return json.dumps(FORM).encode()
    out = io.BytesIO()
    assert m.main([], source=Source(), destination=out) == 0
    assert out.getvalue() == m.canonical(check())
    assert out.getvalue().endswith(b"\n") and b"\r" not in out.getvalue()


@pytest.mark.parametrize("raw,code", [(b"{}", 1), (b"invalid", 1)])
def test_main_non_success_exit_codes(raw, code):
    out = io.BytesIO();assert m.main([], source=io.BytesIO(raw), destination=out) == code
    held(json.loads(out.getvalue()))


def test_read_write_and_usage_failures_do_not_echo_arguments_or_exceptions():
    class Broken:
        def read(self, count):raise OSError("DO-NOT-DISCLOSE")
        def write(self, raw):raise OSError("DO-NOT-DISCLOSE")
    out = io.BytesIO();assert m.main([], source=Broken(), destination=out) == 2
    assert b"DO-NOT-DISCLOSE" not in out.getvalue()
    assert json.loads(out.getvalue())["findings"][0]["code"] == "INPUT_READ_ERROR"
    assert m.main([], source=io.BytesIO(b"{}"), destination=Broken()) == 2
    out = io.BytesIO();assert m.main(["DO-NOT-DISCLOSE"], source=Broken(), destination=out) == 2
    assert b"DO-NOT-DISCLOSE" not in out.getvalue()
    for arg in ("-h", "--help"):
        out = io.BytesIO();assert m.main([arg], source=Broken(), destination=out) == 0
        assert b"stdin" in out.getvalue()


def test_cli_is_byte_repeatable_and_does_not_return_reference_values():
    raw = json.dumps(FORM).encode()
    a = subprocess.run([sys.executable, "-I", "-B", str(SCRIPT)], input=raw, capture_output=True)
    b = subprocess.run([sys.executable, "-I", "-B", str(SCRIPT)], input=raw, capture_output=True)
    assert a.returncode == b.returncode == 0 and a.stdout == b.stdout == m.canonical(check())
    assert a.stderr == b.stderr == b""
    held(json.loads(a.stdout))
    bad = subprocess.run([sys.executable, "-I", "-B", str(SCRIPT)],
                         input=b"# Bearer synthetic-sensitive-token\n{}", capture_output=True)
    assert bad.returncode == 1 and bad.stderr == b""
    assert b"synthetic-sensitive-token" not in bad.stdout


def test_module_has_no_runtime_network_filesystem_or_command_dispatch_imports():
    source = SCRIPT.read_text();tree = ast.parse(source)
    names = {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    names.update(alias.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for alias in n.names)
    assert names <= {"__future__", "json", "re", "sys", "unicodedata", "urllib", "yaml"}
    assert not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                   and n.func.id in {"open", "eval", "exec", "compile", "__import__"}
                   for n in ast.walk(tree))
