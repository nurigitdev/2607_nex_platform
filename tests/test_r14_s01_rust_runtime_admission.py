from copy import deepcopy
from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/deployment"))
import admit_nsl_rust_bundle as c


class RustAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def bundle(self, target="x86_64-unknown-linux-gnu"):
        directory = self.root / target
        directory.mkdir()
        filename = c.TARGETS[target]
        binary = b"mock"
        corpus = b'{"fixture":true}\n'
        manifest = c.parse(c.reference_inputs()[1][target])
        manifest["binary"] = dict(filename=filename, sha256=c.sha(binary), size_bytes=len(binary))
        raw = json.dumps(manifest, sort_keys=True).encode()
        (directory / filename).write_bytes(binary)
        (directory / "runtime-manifest.json").write_bytes(raw)
        (directory / "runtime-manifest.sha256").write_bytes((c.sha(raw) + "  runtime-manifest.json\n").encode())
        (directory / "compatibility-manifest.json").write_bytes(corpus)
        return directory, raw, c.sha(corpus)

    def test_candidate_identity_is_exact_and_keeps_historical_python_admissions(self):
        record = c.expected_admission()
        c.verify_record(record)
        self.assertEqual(record["source_commit"], c.SOURCE)
        self.assertEqual(record["source_tree"], c.TREE)
        self.assertEqual(record["python_oracle"]["commit"], c.ORACLE)
        self.assertEqual(record["parity_lock"]["sha256"], c.PARITY_SHA256)
        self.assertEqual(record["rust_toolchain"], "1.99.1")
        self.assertEqual(record["runtime"]["languages"], ["0.1", "0.2"])
        self.assertEqual(record["runtime"]["ir"], ["1.0", "1.1"])
        self.assertEqual(record["runtime"]["profiles"], ["NSL-0.2-STRICT"])
        self.assertFalse(record["execution_enabled"])
        self.assertFalse(record["production_primary"])
        self.assertFalse(record["python_retirement"])
        self.assertEqual(len(record["historical_python_wheels"]), 3)
        v021 = next(w for w in record["historical_python_wheels"] if w["package_version"] == "0.2.1")
        self.assertEqual(v021["source_revision"], "d53658ec2ab0b42e995fe0ebe80badd53218feec")
        self.assertNotEqual(v021["source_revision"], c.ORACLE)
        self.assertEqual(c.parse(c.read_regular(c.LOCK, c.MAX_JSON)), record)

    def test_every_identity_version_digest_and_activation_mutation_is_rejected(self):
        good = c.expected_admission()
        changes = [lambda r: r.update(source_commit="0" * 40), lambda r: r.update(source_tree="0" * 40),
            lambda r: r.update(rust_toolchain="1.99.2"), lambda r: r.update(cargo_lock_sha256="0" * 64),
            lambda r: r["runtime"].update(implementation="0.2.2"), lambda r: r["runtime"].update(ir=["1.2"]),
            lambda r: r["runtime"].update(languages=["0.3"]), lambda r: r["runtime"].update(profiles=["OTHER"]),
            lambda r: r["runtime"]["wire"].update(execution_job="2.0"),
            lambda r: r["python_oracle"].update(commit="0" * 40), lambda r: r["parity_lock"].update(sha256="0" * 64),
            lambda r: r["compatibility_corpus"].update(sha256="0" * 64),
            lambda r: r["targets"].pop("x86_64-pc-windows-msvc"), lambda r: r.update(execution_enabled=True),
            lambda r: r.update(production_primary=0), lambda r: r.update(unknown=True),
            lambda r: r["historical_python_wheels"].clear()]
        for key in ("runtime_manifest_sha256", "bundle_tar_sha256", "artifact_zip_sha256"):
            changes.append(lambda r, key=key: r["targets"]["x86_64-unknown-linux-gnu"].update({key:"0" * 64}))
        for change in changes:
            record = deepcopy(good)
            change(record)
            with self.assertRaises(c.RustAdmissionError):
                c.verify_record(record)

    def test_real_reference_tampering_and_historical_wheel_replacement_are_rejected(self):
        refs = self.root / "refs"
        shutil.copytree(c.REFERENCES, refs)
        for relative in ("rust-parity-lock.json", "compatibility-manifest.json", "x86_64-unknown-linux-gnu/runtime-manifest.json"):
            path = refs / relative
            raw = path.read_bytes()
            path.write_bytes(raw + b" ")
            with patch.object(c, "REFERENCES", refs), self.assertRaises(c.RustAdmissionError):
                c.reference_inputs()
            path.write_bytes(raw)
        wheel = self.root / "deployment/locks/nsl-v0.1-wheel.json"
        wheel.parent.mkdir(parents=True)
        wheel.write_bytes(b"{}")
        with patch.object(c, "ROOT", self.root), self.assertRaises(c.RustAdmissionError):
            c.reference_inputs()

    def test_both_targets_verify_without_executing_any_process(self):
        with patch("subprocess.Popen", side_effect=AssertionError("execution forbidden")):
            for target in c.TARGETS:
                directory, raw, corpus = self.bundle(target)
                c.inspect_bundle(directory, raw, corpus)

    def test_missing_empty_and_over_limit_target_sets_are_rejected_before_reading(self):
        for values in ({}, {"x86_64-unknown-linux-gnu": self.root}, dict.fromkeys([*c.TARGETS, "unapproved"], self.root)):
            with self.assertRaises(c.RustAdmissionError):
                c.admit_bundles(values)

    def test_admission_inspects_both_bundles_and_rejects_tampering_at_the_entry_point(self):
        parity, _, historical = c.reference_inputs()
        bundles, manifests = {}, {}
        corpus = b'{"fixture":true}\n'
        parity["corpus"]["sha256"] = c.sha(corpus)
        for target in c.TARGETS:
            directory, raw, _ = self.bundle(target)
            bundles[target], manifests[target] = directory, raw
        with patch.object(c, "reference_inputs", return_value=(parity, manifests, historical)):
            record = c.admit_bundles(bundles)
            self.assertEqual(set(record["targets"]), set(c.TARGETS))
            self.assertEqual(record["source_commit"], c.SOURCE)
            self.assertFalse(record["execution_enabled"])
            for target in c.TARGETS:
                filename = c.TARGETS[target]
                self.assertEqual(record["targets"][target]["binary"]["sha256"], c.sha(b"mock"))
                (bundles[target] / filename).write_bytes(b"evil")
                with self.assertRaises(c.RustAdmissionError):
                    c.admit_bundles(bundles)
                (bundles[target] / filename).write_bytes(b"mock")

    def test_manifest_binary_corpus_and_checksum_tampering_rejects_without_publication(self):
        directory, raw, corpus = self.bundle()
        for filename in ("runtime-manifest.json", "runtime-manifest.sha256", "nsl-rs-runner", "compatibility-manifest.json"):
            path = directory / filename
            original = path.read_bytes()
            path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
            with self.assertRaises(c.RustAdmissionError):
                c.inspect_bundle(directory, raw, corpus)
            path.write_bytes(original)
        self.assertFalse((self.root / "new-lock.json").exists())

    def test_empty_missing_extra_and_unsupported_bundle_members_reject(self):
        directory, raw, corpus = self.bundle()
        binary = directory / "nsl-rs-runner"
        original = binary.read_bytes()
        for action in (lambda: binary.unlink(), lambda: binary.write_bytes(b""), lambda: (directory / "extra").write_bytes(b"x")):
            action()
            with self.assertRaises(c.RustAdmissionError):
                c.inspect_bundle(directory, raw, corpus)
            binary.write_bytes(original)
            (directory / "extra").unlink(missing_ok=True)
        for target, filename in (("unknown", "nsl-rs-runner"), ("x86_64-unknown-linux-gnu", "../nsl-rs-runner")):
            changed = c.parse(raw)
            changed.update(target_triple=target)
            changed["binary"]["filename"] = filename
            with self.assertRaises(c.RustAdmissionError):
                c.inspect_bundle(directory, c.canonical(changed), corpus)
        for invalid in (self.root / "missing", binary):
            with self.assertRaises(c.RustAdmissionError):
                c.inspect_bundle(invalid, raw, corpus)

    def test_read_boundaries_zero_one_max_minus_one_max_and_max_plus_one(self):
        path = self.root / "input"
        for n in (0, 1, 7, 8, 9):
            path.write_bytes(b"x" * n)
            if n in (0, 9):
                with self.assertRaises(c.RustAdmissionError): c.read_regular(path, 8)
            else:
                self.assertEqual(c.read_regular(path, 8), b"x" * n)
        with self.assertRaises(c.RustAdmissionError): c.read_regular(self.root / "missing", 8)
        with patch.object(Path, "open", side_effect=OSError("private endpoint")):
            with self.assertRaisesRegex(c.RustAdmissionError, "^file: unavailable$"): c.read_regular(path, 16)
        path.write_bytes(b"x")
        with patch.object(Path, "stat") as stat:
            stat.return_value.st_size = 1
            stat.return_value.st_mode = 0o100644
            with patch.object(Path, "is_file", return_value=True), patch.object(Path, "open") as opened:
                opened.return_value.__enter__.return_value.read.return_value = b"x" * 9
                with self.assertRaises(c.RustAdmissionError): c.read_regular(path, 8)

    def test_symbolic_links_are_not_regular_admission_inputs(self):
        directory, raw, corpus = self.bundle()
        link = self.root / "linked"
        try:
            link.symlink_to(directory, target_is_directory=True)
        except OSError:
            self.skipTest("Host does not grant symlink creation")
        with self.assertRaises(c.RustAdmissionError): c.inspect_bundle(link, raw, corpus)
        binary = directory / "nsl-rs-runner"
        replacement = self.root / "replacement"
        binary.rename(replacement)
        binary.symlink_to(replacement)
        with self.assertRaises(c.RustAdmissionError): c.inspect_bundle(directory, raw, corpus)

    def test_json_bounds_duplicates_nonfinite_utf8_and_recursive_values_reject(self):
        with patch.object(c, "MAX_JSON", 8):
            for n in (2, 7, 8): self.assertEqual(c.parse(b"{}" + b" " * (n - 2)), {})
            for raw in (b"", b"x", b"{}" + b" " * 7):
                with self.assertRaises(c.RustAdmissionError): c.parse(raw)
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b'{"x":-Infinity}', b'\xff', b'[]', b'null', b'{'):
            with self.assertRaises(c.RustAdmissionError): c.parse(raw)
        with self.assertRaises(c.RustAdmissionError): c.parse(b'{"x":' * 2000 + b'0' + b'}' * 2000)
        for n in (1, c.MAX_JSON_DEPTH - 1, c.MAX_JSON_DEPTH):
            self.assertIsInstance(c.parse(b'{"x":' * n + b'0' + b'}' * n), dict)
        with self.assertRaises(c.RustAdmissionError): c.parse(b'{"x":' * (c.MAX_JSON_DEPTH + 1) + b'0' + b'}' * (c.MAX_JSON_DEPTH + 1))
        self.assertEqual(c.parse(json.dumps(dict(x='[{}]"\\')).encode()), dict(x='[{}]"\\'))
        with patch.object(c.json, "loads", side_effect=RecursionError):
            with self.assertRaises(c.RustAdmissionError): c.parse(b'{}')
        for value in (dict(x=float("nan")), dict(x=object()), dict(x="\ud800")):
            with self.assertRaises(c.RustAdmissionError): c.canonical(value)

    def test_publication_is_exclusive_and_rejects_invalid_records_before_writing(self):
        destination = self.root / "entry.json"
        record = c.expected_admission()
        c.publish(record, destination)
        original = destination.read_bytes()
        self.assertEqual(c.parse(original), record)
        with self.assertRaises(FileExistsError): c.publish(record, destination)
        self.assertEqual(destination.read_bytes(), original)
        bad = deepcopy(record)
        bad["execution_enabled"] = True
        other = self.root / "invalid.json"
        with self.assertRaises(c.RustAdmissionError): c.publish(bad, other)
        self.assertFalse(other.exists())

    def test_cli_record_check_explicit_publication_and_safe_error_output(self):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(c.main([]), 0)
        self.assertEqual(json.loads(output.getvalue())["status"], "PASS")
        with redirect_stderr(io.StringIO()) as error:
            self.assertEqual(c.main(["--write-lock"]), 1)
        self.assertNotIn(str(self.root), error.getvalue())
        record = c.expected_admission()
        for write in (False, True):
            args = ["--bundle-root", str(self.root)] + (["--write-lock"] if write else [])
            with patch.object(c, "admit_bundles", return_value=record), patch.object(c, "publish") as publish, redirect_stdout(io.StringIO()):
                self.assertEqual(c.main(args), 0)
                self.assertEqual(publish.call_count, int(write))


if __name__ == "__main__":
    unittest.main()
