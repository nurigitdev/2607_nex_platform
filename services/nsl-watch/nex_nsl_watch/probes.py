"""Reuse the admitted compiler and read-only Python replay observer unchanged."""
from copy import deepcopy
import asyncio
import hashlib

from nex_nsl_primary_admission import AdmittedNativePrimary
from nex_nsl_primary_compile import compile_native, DEFAULT_LIMITS
from nex_nsl_primary_shadow import PythonReplayObserver
from nex_nsl_primary_snapshot_validation import authorize_read
from nex_nsl_primary_validation import validate_execution
from nsl.api import SkillExecutionJob
from nsl.cli_config import load_tool_catalog_document
from nsl.compiler import NslCompiler
from nsl.diagnostics import CompileError
from nsl.source import SourceFile

from .model import PARENT, PRODUCER, canonical, digest, fail, hash_ref, WatchError


def admitted(watch, admission):
    if not isinstance(admission, AdmittedNativePrimary) or admission.environment != watch.environment or admission.admission_sha256 != PARENT or admission.source_commit != PRODUCER:
        fail('$.watch.admission')
    hash_ref(admission.expected_binary_sha256)


def projection(result):
    """Full success bytes/hashes; failure code, phase and source location.

    Legacy Python exposes a location, not an end span. The existing full Oracle
    compiler gate retains full Rust SourceSpan comparison; this adapter compares
    exactly the location both public compiler APIs expose, without inventing it.
    """
    if result['compiled']:
        return dict(compiled=True, nso_hex=result['nso_hex'], semantic_hash=result['semantic_hash'], source_bundle_hash=result['source_bundle_hash'])
    d = result['diagnostic']
    start = d['span']['start'] if d.get('span') else None
    return dict(compiled=False, code=d['code'], phase=d['phase'], location=None if start is None else dict(line=start['line'], column=start['column']))


class CompileWatch:
    """Compilation has no provider/resume/storage dispatch port."""
    def __init__(self, *, watch, admission):
        admitted(watch, admission)
        self.watch, self.admission = watch, admission

    def compare(self, case_id, *, source_id, logical_path, source, catalog):
        if self.watch._expected.get(case_id) != 'compile':
            fail('$.watch.case')
        # Source is process-local and never included in a Watch report.
        canonical(dict(source=source, source_id=source_id, logical_path=logical_path, catalog=catalog), self.watch.limits)
        observed = None
        try:
            native = asyncio.run(compile_native(environment=self.watch.environment, source_id=source_id, logical_path=logical_path, source=source, includes={}, catalog=catalog, limits=DEFAULT_LIMITS, executable=self.admission.executable, expected_binary_sha256=self.admission.expected_binary_sha256))
            observed = projection(native)
            try:
                result = NslCompiler(load_tool_catalog_document(catalog)).compile(SourceFile(source_id, logical_path, source))
                reference = dict(compiled=True, nso_hex=result.nso_bytes.hex(), semantic_hash=result.semantic_hash, source_bundle_hash=result.source_bundle_hash)
            except CompileError as exc:
                d = exc.diagnostic
                reference = dict(compiled=False, code=d.code.value, phase=d.phase.value, location=None if d.location is None else dict(line=d.location.line, column=d.location.column))
            self.watch.compare(case_id, observed, reference)
            return deepcopy(native)
        except Exception:
            self.watch.record(case_id, status='ERROR', primary_hash=digest(canonical(observed, self.watch.limits)), reference_hash=None, path='$.watch.compile')
            raise WatchError('$.watch.compile') from None


class ReplayWatchObserver:
    """Explicit Worker observer seam: preserves the existing report shape.

    The host pins its original submitted Job bytes. The existing authenticated
    store must disclose the exact saved execution under current authority. No
    snapshot writer, native Runtime/RESUME or business port is exposed by Watch.
    Failures remain observational; the existing Worker isolates observer errors.
    """
    def __init__(self, *, watch, admission, case_id, snapshots, nso_bytes, catalog_document, job_sha256):
        admitted(watch, admission)
        if watch._expected.get(case_id) not in ('read_replay', 'write_replay'):
            fail('$.watch.case')
        hash_ref(job_sha256)
        if snapshots.store.binding.get('admission_sha256') != PARENT or snapshots.store.binding.get('backend_profile') != 'DEV_TEST_RUST_PRIMARY':
            fail('$.watch.binding')
        self.watch, self.case_id, self.snapshots = watch, case_id, snapshots
        self.job_hash = job_sha256
        self.binding_hash = digest(canonical(snapshots.store.binding, watch.limits))
        self.observer = PythonReplayObserver(snapshots=snapshots, nso_bytes=nso_bytes, catalog_document=catalog_document)

    def _current(self):
        self.snapshots.store.authorize()
        authorize_read(self.snapshots.current(), self.snapshots.store.binding)
        if digest(canonical(self.snapshots.store.binding, self.watch.limits)) != self.binding_hash:
            fail('$.watch.binding')

    def __call__(self, frame, execution):
        # Fingerprints are safe to retain; raw inputs/outputs/evidence are not.
        raw = canonical(execution, self.watch.limits)
        try:
            self._current()
            b = self.snapshots.store.binding
            job = SkillExecutionJob.from_data(frame['job']).to_data()
            if digest(canonical(job, self.watch.limits)) != self.job_hash or frame['business_operation_id'] != b['business_operation_id']:
                fail('$.watch.job')
            for key in ('execution_id', 'skill_id', 'skill_version'):
                if job[key] != b[key]:
                    fail('$.watch.job')
            if job['expected_semantic_hash'] != b['semantic_hash'] or job['principal']['tenant_id'] != b['tenant_id'] or job['principal']['subject_id'] != b['subject_id']:
                fail('$.watch.job')
            if hashlib.sha256(canonical(job['inputs'], self.watch.limits)).hexdigest() != b['input_hash']:
                fail('$.watch.job')
            phase = execution['phase']
            if frame['action'] != phase or (phase == 'RESUME') != (self.watch._expected[self.case_id] == 'write_replay'):
                fail('$.watch.phase')
            validated = validate_execution(execution, b)
            stored = self.snapshots.store.load(phase)
            if stored is None or canonical(stored, self.watch.limits) != raw:
                fail('$.watch.primary')
            report = self.observer(deepcopy(frame), validated)
            self._current()
            if canonical(self.snapshots.store.load(phase), self.watch.limits) != raw:
                fail('$.watch.primary')
            self.watch.record(self.case_id, status='MATCH', primary_hash=digest(raw), reference_hash=digest(canonical(report, self.watch.limits)), path=None)
            return report
        except Exception as exc:
            semantic = getattr(exc, 'path', None) in ('$.shadow.read.result', '$.shadow.write.outcome')
            self.watch.record(self.case_id, status='MISMATCH' if semantic else 'ERROR', primary_hash=digest(raw), reference_hash=None, path='$.watch.replay')
            raise WatchError('$.watch.replay') from None
