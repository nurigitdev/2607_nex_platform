"""Verify original producer manifests against an externally pinned rehearsal entry."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/nsl-production"), str(ROOT / "services/_shared"), str(ROOT / "scripts/deployment")]
from nex_nsl_production.read_admission import admit, BINARIES, sha, file_bytes
from limited_read_bundle import SOURCE_FILES, blob


def verify_producer(run, jobs, artifacts, source):
    if run.get("head_sha") != source or run.get("conclusion") != "success" or run.get("run_attempt") != 1 or run.get("path") != ".github/workflows/nsl-limited-read-host.yml" or run.get("repository", {}).get("full_name") != "nurigitdev/2607_nex_platform":
        raise ValueError("unqualified producer")
    names = {j["name"]:j for j in jobs}
    expected = {"historical-python", "read-host (ubuntu-latest, 3.12.16, x86_64-unknown-linux-gnu)", "read-host (windows-latest, 3.12.10, x86_64-pc-windows-msvc)"}
    if set(names) != expected or any(j.get("conclusion") != "success" for j in jobs):
        raise ValueError("producer jobs incomplete")
    for target in BINARIES:
        matches = [a for a in artifacts if a["name"] == "limited-read-host-" + target and not a["expired"]]
        if len(matches) != 1 or not matches[0].get("digest", "").startswith("sha256:"):
            raise ValueError("producer artifact missing")


def verify(entry, pin, bundles):
    raw = file_bytes(entry, 2_097_152)
    source = json.loads(raw)["source_commit"]
    expected = {p:sha(blob(source, p)) for p in SOURCE_FILES}
    result = {}
    for target in BINARIES:
        admitted = admit(raw, pin, bundles[target], target)
        manifest = json.loads(admitted._manifest)
        if manifest["source_files_sha256"] != expected:
            raise ValueError("producer source inventory changed")
        result[target] = str(admitted.bundle / BINARIES[target])
    return dict(status="PASS", realm="rehearsal", production_admission=False, entry_sha256=pin, source_commit=source, executables=result)


if __name__ == "__main__":
    p=argparse.ArgumentParser();p.add_argument("--entry",type=Path,required=True);p.add_argument("--pin",required=True);p.add_argument("--linux",type=Path,required=True);p.add_argument("--windows",type=Path,required=True);a=p.parse_args()
    print(json.dumps(verify(a.entry,a.pin,dict(zip(BINARIES,(a.linux,a.windows),strict=True)))))
