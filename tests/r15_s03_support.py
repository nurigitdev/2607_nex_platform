"""Pinned synthetic captures; no live business provider is constructed."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services/nsl-watch'))
from nex_nsl_watch.model import CompatibilityWatch, WatchLimits, PARENT, PRODUCER, digest, canonical
from nex_nsl_primary_admission import AdmittedNativePrimary
from test_ae_r15_s01_shadow import observer

LIMITS = WatchLimits(1024, 8_388_608, 128, 100_000)


def watch(cases=None):
    return CompatibilityWatch(environment='test', expected_cases=cases or {'case': 'offline'}, limits=LIMITS)


def admission():
    binary = Path(os.environ.get('NEX_R15_PRIMARY_HOST', ROOT / ('reports/r15-s01/admitted-bundles/' + ('x86_64-pc-windows-msvc' if os.name == 'nt' else 'x86_64-unknown-linux-gnu') + '/bundle/nex-nsl-dev-test-primary-host' + ('.exe' if os.name == 'nt' else ''))))
    return AdmittedNativePrimary('test', PARENT, PRODUCER, binary, digest(binary.read_bytes()))


def replay(name='read-0.1'):
    d, b, backend, unused = observer(name)
    job = d['frame']['job']
    b.update(admission_sha256=PARENT, backend_profile='DEV_TEST_RUST_PRIMARY')
    b['input_hash'] = hashlib.sha256(canonical(job['inputs'], LIMITS)).hexdigest()
    backend.store.authorize = lambda: None
    backend.store.load = lambda phase: deepcopy(d['result']['execution'])
    return d, b, backend
