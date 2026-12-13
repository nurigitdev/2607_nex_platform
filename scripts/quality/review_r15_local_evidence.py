"""Offline inventory review for the qualified R15 preparation baseline.

Reads fixed repository evidence and local Git objects only. Never imports host
adapters, resolves operating/secret references, executes a runtime, or grants a
cutover decision. Exit 0 means local consistency, with operating work deferred.
"""
from __future__ import annotations

import argparse
from decimal import Decimal, DecimalException
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tempfile

ORACLE = '28a949ec96581cbdc52c8133527b23bb5b72ee0a'
CORE = '8352c9eefd89d28ca242198fc2d14316a342b5fd'
NSL_SOURCE = '3100ccf58ff70658e3bc08f4670af2f9895ad8ae'
LOCK_BASE = '7d78a7b6aa2ef041bf8337bfd6028d57c8a7ef18'
PARENT_SOURCE = '8e4906e2b0e485a1ee90e65b42a4bcfd3ed6caab'
READ_SOURCE = '6a4001b41d02822afd643756a555babbde58fea2'
PARENT = '7db6ffe8fdb833df5035c09d46bbf178d92dcdaad141407be6eb1f05b52c2896'
READ_PIN = '362e9760432af637dfeb97eba8becedbc7a260e40c543b03326c59c6ce06721b'
PARITY = '0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074'
ORACLE_LOCK = '0fa65de90dd3fb1742e51754615cd14bfab371128e92338d985191648d1d37ce'
JSON_LIMIT = 2_097_152
FILE_LIMIT = 16_777_216
TREE_LIMIT = 67_108_864
MAX_FILES = 2048
TARGETS = ('x86_64-pc-windows-msvc', 'x86_64-unknown-linux-gnu')
# Digests are independently pinned in this reviewed tool, never supplied by the
# inspected records. Updating the reference requires an explicit code review.
PINS = {
 'oracle': ('nsl', 'rust-transition/baseline/python-oracle-lock.json', ORACLE_LOCK),
 'parity': ('nsl', 'rust-transition/baseline/rust-parity-lock.json', PARITY),
 'r14': ('platform', 'rust-transition/evidence/r14-shadow-acceptance.json', 'c30499ca93421fa9d58124ad89998b12bf1d2ae4b3fc6e96baed2ab020d7ec83'),
 's01': ('platform', 'docs/slices/r15_s01_acceptance.json', '2cba97d4e9c27b8fbfddc20b46cbd8cb0e2743a6d51f7106bd662071336b1132'),
 'inputs': ('platform', 'docs/slices/r15_s02_operating_input_discovery.json', '7f51056e98ed23ffc1d028b5bf80d45f7cfa6e569c360b134541f019326756b5'),
 's02': ('platform', 'docs/slices/r15_s02_read_isolation_evidence.json', 'd6c155ccab4a40b4dd1e97ea57fac44b38caedcb3e301d2a2aa83f527d73eeef'),
 's03': ('platform', 'docs/slices/r15_s03_isolated_watch_acceptance.json', '89d92df0fefb39b9cfdae83175bf28ddfbf2da4e0593ab3f7c6cf2e6c699c7a4'),
 'parent': ('platform', 'deployment/locks/nsl-rust-native-primary-v1-'+PARENT_SOURCE+'.json', PARENT),
 'read': ('platform', 'deployment/locks/nsl-limited-read-v1-'+READ_SOURCE+'.json', READ_PIN),
 'production-policy': ('platform', 'deployment/environments/production.yaml', '46e39882fac3d54a3b80791d76f5fa2ed3bf47613b1d0d70a11a230ac4ca69d6'),
}
GAPS = (
 'ACTUAL_OPERATING_TENANT_AND_AUTHORITY', 'PROTECTED_OPERATING_CONFIGURATION',
 'PRODUCTION_HOST_AND_ADMISSION', 'BOUNDED_OPERATING_PRIMARY_ACCEPTANCE',
 'OPERATING_WATCH_AUTHORITY_AND_EVIDENCE', 'OPERATING_ROLLBACK_VERIFICATION',
 'CUTOVER_BOUND_EOS_AND_DEFECT_REVIEW',
)


class ReviewError(Exception):
    """Controlled audit finding, never a raw filesystem/parser exception."""
    def __init__(self, code):self.code = code


def sha(raw):return hashlib.sha256(raw).hexdigest()


def relative(name):
    if type(name) is not str or not 0 < len(name) <= 512 or '\\' in name or ':' in name or any(ord(c) < 32 for c in name):
        raise ReviewError('UNSAFE_REFERENCE')
    p = PurePosixPath(name)
    if p.is_absolute() or any(v in ('', '.', '..') for v in name.split('/')):
        raise ReviewError('UNSAFE_REFERENCE')
    return name


def hash_value(value):
    if type(value) is not str or re.fullmatch('[0-9a-f]{64}', value) is None:
        raise ReviewError('INVALID_INVENTORY')
    return value


def decode(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= JSON_LIMIT:
        raise ReviewError('JSON_BYTES_LIMIT')
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:raise ReviewError('JSON_DUPLICATE_KEY')
            result[key] = value
        return result
    def reject(_):raise ReviewError('JSON_NONFINITE_NUMBER')
    def number(raw_number):
        try:value = Decimal(raw_number)
        except DecimalException:raise ReviewError('JSON_NUMBER_RANGE')from None
        if not value.is_finite():raise ReviewError('JSON_NUMBER_RANGE')
        return value
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=pairs, parse_float=number, parse_constant=reject)
        pending = [(value, 1)]; nodes = 0
        while pending:
            item, depth = pending.pop(); nodes += 1
            if depth > 128 or nodes > 100_000:raise ReviewError('JSON_STRUCTURE_LIMIT')
            children = item.values() if type(item) is dict else item if type(item) is list else ()
            if nodes + len(pending) + len(children) > 100_000:raise ReviewError('JSON_STRUCTURE_LIMIT')
            pending.extend((v, depth + 1) for v in children)
        if type(value) is not dict:raise ReviewError('JSON_OBJECT_REQUIRED')
        return value
    except ReviewError:raise
    except (ValueError, UnicodeError, TypeError, RecursionError):raise ReviewError('INVALID_JSON') from None


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()


class LocalRepository:
    """Allowlisted caller paths; no external configuration dereferencing."""
    def __init__(self, root):
        supplied = os.fspath(root)
        if supplied.startswith(('//', '\\\\')) or '://' in supplied:
            raise ReviewError('LOCAL_ROOT_REQUIRED')
        try:
            self.root = Path(root).resolve()
            if not self.root.is_dir():raise ReviewError('LOCAL_ROOT_UNAVAILABLE')
        except (OSError, RuntimeError):raise ReviewError('LOCAL_ROOT_UNAVAILABLE')from None
        self.remaining_bytes = 134_217_728

    def file(self, name):
        relative(name);path = self.root
        try:
            for part in name.split('/'):
                path = path / part
                if path.is_symlink() or path.is_junction():raise ReviewError('UNSAFE_LOCAL_LINK')
            info = path.stat()
            if not stat.S_ISREG(info.st_mode):raise ReviewError('NOT_REGULAR_FILE')
            if not 0 <= info.st_size <= FILE_LIMIT:raise ReviewError('FILE_BYTES_LIMIT')
            if info.st_size > self.remaining_bytes:raise ReviewError('READ_BUDGET_EXCEEDED')
            with path.open('rb') as stream:raw = stream.read(FILE_LIMIT + 1)
            self.remaining_bytes -= max(info.st_size,len(raw))
            if len(raw) > FILE_LIMIT:raise ReviewError('FILE_BYTES_LIMIT')
            if self.remaining_bytes < 0:raise ReviewError('READ_BUDGET_EXCEEDED')
            if len(raw) != info.st_size:raise ReviewError('FILE_CHANGED_DURING_READ')
            return raw
        except FileNotFoundError:raise ReviewError('MISSING_FILE') from None
        except ReviewError:raise
        except OSError:raise ReviewError('LOCAL_READ_ERROR') from None

    def git(self, *args):
        # Plumbing only. In particular, an absent promisor object must never
        # invoke a lazy fetch or credential prompt. No config/hook is executed.
        env = os.environ | dict(GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='', GIT_TERMINAL_PROMPT='0', GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        try:
            result = subprocess.run(['git', '--no-optional-locks', '--no-replace-objects', '-C', str(self.root), '-c', 'core.fsmonitor=false', '-c', 'protocol.allow=never', *args], capture_output=True, env=env, timeout=15)
            if result.returncode:raise ReviewError('LOCAL_GIT_REFERENCE_UNAVAILABLE')
            return result.stdout
        except ReviewError:raise
        except (OSError, subprocess.TimeoutExpired):raise ReviewError('LOCAL_GIT_REFERENCE_UNAVAILABLE') from None

    def tree(self, commit, prefixes):
        raw = self.git('ls-tree', '-rlz', commit, '--', *prefixes)
        rows = [v for v in raw.split(b'\0') if v]
        if not 0 < len(rows) <= MAX_FILES:raise ReviewError('INVALID_INVENTORY')
        result = {};total = 0
        try:
            for row in rows:
                header, path = row.split(b'\t', 1);mode, kind, oid, size = header.split()
                name = relative(path.decode('utf-8'));size = int(size)
                if mode not in (b'100644', b'100755') or kind != b'blob' or not 0 <= size <= FILE_LIMIT or name in result:raise ReviewError('INVALID_INVENTORY')
                if not any(name == p or name.startswith(p+'/') for p in prefixes):raise ReviewError('INVALID_INVENTORY')
                oid = oid.decode('ascii')
                if re.fullmatch('(?:[0-9a-f]{40}|[0-9a-f]{64})',oid)is None:raise ReviewError('INVALID_INVENTORY')
                result[name] = (oid, size);total += size
            if total > TREE_LIMIT:raise ReviewError('INVENTORY_BYTES_LIMIT')
            return result
        except ReviewError:raise
        except (ValueError, UnicodeError):raise ReviewError('INVALID_INVENTORY') from None

    def object(self, oid, size):
        if type(oid)is not str or re.fullmatch('(?:[0-9a-f]{40}|[0-9a-f]{64})',oid)is None or type(size)is not int or not 0 <= size <= FILE_LIMIT:raise ReviewError('INVALID_GIT_OBJECT')
        raw = self.git('cat-file', 'blob', oid)
        if len(raw) != size:raise ReviewError('INVALID_GIT_OBJECT')
        return raw


class Reviewer:
    def __init__(self, platform, nsl):
        self.repos = dict(platform=platform, nsl=nsl)
        self.checks = {};self.findings = [];self.documents = {};self.groups = {}

    def finding(self, item, code):self.findings.append(dict(item=item, code=code))

    def checked(self, repo, path, expected, *, optional=False):
        item = repo+':'+relative(path)
        hash_value(expected)
        prior = self.checks.get(item)
        if prior is not None:
            if prior['expected_sha256'] != expected:
                self.finding(item, 'CONFLICTING_EXPECTED_DIGEST')
                return None
            return prior.get('_raw')
        result = dict(expected_sha256=expected)
        try:
            raw = self.repos[repo].file(path);observed = sha(raw);result['observed_sha256'] = observed
            if observed != expected:raise ReviewError('HASH_MISMATCH')
            result.update(status='MATCH', _raw=raw)
        except ReviewError as error:
            result['status'] = 'NOT_AVAILABLE' if optional and error.code == 'MISSING_FILE' else 'INVALID'
            if result['status'] == 'INVALID':self.finding(item, error.code)
        self.checks[item] = result
        return result.get('_raw')

    def document(self, name, repo, path, expected):
        raw = self.checked(repo, path, expected)
        if raw is None:return None
        try:
            value = decode(raw);self.documents[name] = value;return value
        except ReviewError as error:self.finding(repo+':'+path, error.code);return None

    def require(self, name, path, expected):
        try:
            value = self.documents[name]
            for key in path.split('.'):value = value[key]
            if type(value) is not type(expected) or value != expected:raise ValueError()
        except (KeyError, TypeError, ValueError):self.finding(name+':'+path, 'IDENTITY_OR_SCOPE_CONTRADICTION')

    def inventory(self, name, values, count, repo='platform'):
        try:
            if type(values) is not dict or len(values) != count or not 0 < count <= MAX_FILES:raise ReviewError('INVALID_INVENTORY')
            validated = [(relative(p), hash_value(h)) for p,h in values.items()]
            self.groups[name] = count
            for path, expected in sorted(validated):self.checked(repo, path, expected)
        except ReviewError as error:self.finding(name, error.code)

    def tree(self, group, repo, commit, prefixes, count=None):
        try:
            values = self.repos[repo].tree(commit, prefixes)
            if count is not None and len(values) != count:raise ReviewError('INVALID_INVENTORY')
            self.groups[group] = len(values)
            for path, (oid,size) in sorted(values.items()):
                raw = self.repos[repo].object(oid,size)
                self.checked(repo,path,sha(raw))
        except ReviewError as error:self.finding(group,error.code)

    def run(self):
        for name,(repo,path,expected) in sorted(PINS.items()):
            if name == 'production-policy':self.checked(repo,path,expected)
            else:self.document(name,repo,path,expected)
        conditions = (
         ('oracle','commit',ORACLE),('parity','status','FROZEN'),('parity','rust.commit',CORE),('parity','python_oracle.commit',ORACLE),('parity','python_oracle.lock_sha256',ORACLE_LOCK),('parity','production_primary',False),
         ('r14','status','ACCEPTED'),('r14','R14_exit_gate.status','PASS'),('r14','immutable_baselines.oracle_commit',ORACLE),('r14','immutable_baselines.core_commit',CORE),
         ('s01','status','PASS'),('s01','oracle.commit',ORACLE),('s01','admission.sha256',PARENT),
         ('inputs','tenant_id',None),('inputs','protected_production_config_path',None),('inputs','scope_status','USER_APPROVED_READ_ONLY_LIMITS_ACTIVATION_NOT_STARTED'),
         ('s02','slice_status','INCOMPLETE'),('s02','isolated_read_status','VERIFIED'),('s02','production_admission',False),('s02','production_contact',False),('s02','production_activation_started',False),
         ('s03','slice_status','PARTIAL_OPERATING_ACCEPTANCE_DEFERRED'),('s03','development_isolated_status','PASS'),('s03','production_admission',False),('s03','production_contact',False),('s03','production_observation_started',False),('s03','r15_s02','INCOMPLETE'),
         ('read','realm','rehearsal'),('read','production_admission',False),('read','source_commit',READ_SOURCE),('read','bounds.window_seconds',1800),('read','bounds.max_new_jobs',10),('read','bounds.max_inflight',1),
         ('parent','production_primary',False),('parent','source.commit',PARENT_SOURCE),
        )
        for name,path,expected in conditions:
            if name in self.documents:self.require(name,path,expected)
        for name in ('s02','s03'):
            for field, expected in (('oracle_commit',ORACLE),('core_commit',CORE),('parity_lock_sha256',PARITY)):
                if name in self.documents:self.require(name,field,expected)
        for kind,commit,count,manifest,binary in (
          ('parent',PARENT_SOURCE,660,'native-primary-host-manifest.json','nex-nsl-dev-test-primary-host'),
          ('read',READ_SOURCE,701,'limited-read-manifest.json','nex-nsl-limited-read-host')):
            entry = self.documents.get(kind)
            if entry is None:continue
            try:
                if set(entry['targets']) != set(TARGETS):raise ReviewError('INVALID_TARGETS')
                first = None
                for target in TARGETS:
                    pin = entry['targets'][target]
                    directory = ('deployment/locks/rust-native-primary/' if kind=='parent' else 'deployment/locks/limited-read/')+commit+'/'+target
                    value = self.document(kind+':'+target,'platform',directory+'/'+manifest,hash_value(pin['manifest_sha256']))
                    if value is None:continue
                    source = value['source_files_sha256']
                    if first is not None and first != source:self.finding(kind,'TARGET_SOURCE_INVENTORY_MISMATCH')
                    first = source
                    self.inventory(kind+':'+target,source,count)
                    expected_binary = dict(filename=binary+('.exe'if target.endswith('msvc')else''),sha256=pin['binary_sha256'],size_bytes=pin['binary_size_bytes'])
                    if value['binary'] != expected_binary:self.finding(kind+':'+target,'BINARY_METADATA_MISMATCH')
                    if kind == 'parent':cache = 'reports/r15-s01/admitted-bundles/'+target+'/bundle/'
                    else:cache = 'reports/r15-s02/producer-48765138324/limited-read-host-'+target+'/bundle/'
                    self.checked('platform',cache+expected_binary['filename'],hash_value(pin['binary_sha256']),optional=True)
            except (KeyError,TypeError,ReviewError) as error:
                self.finding(kind,error.code if isinstance(error,ReviewError)else 'INVALID_MANIFEST')
        s03 = self.documents.get('s03')
        if s03 is not None:self.inventory('watch',s03.get('source_files_sha256'),13)
        parity = self.documents.get('parity')
        if parity is not None:
            self.inventory('original-rust-bundle-records',parity['qualification']['original_records_sha256'],13,repo='nsl')
            self.checked('nsl',parity['qualification']['revalidation_path'],parity['qualification']['revalidation_sha256'])
            self.checked('nsl',parity['corpus']['manifest_path'],parity['corpus']['sha256'])
        self.tree('original-locks','platform',LOCK_BASE,('deployment/locks',),56)
        self.tree('qualified-rust-source','nsl',NSL_SOURCE,('rust',))
        self.tree('qualified-python-source','nsl',NSL_SOURCE,('nsl',),65)
        self.tree('qualified-workflow-source','nsl',NSL_SOURCE,('.github/workflows/nsl-rust-quality.yml','.github/workflows/nsl-quality.yml'),2)
        failures = sorted(self.findings,key=lambda v:(v['item'],v['code']))
        public = {name:{k:v for k,v in row.items()if k!='_raw'}for name,row in sorted(self.checks.items())}
        missing = sum(v['status']=='NOT_AVAILABLE'for v in public.values())
        status = 'CONSISTENT' if not failures else 'INCOMPLETE' if all(v['code'] in ('MISSING_FILE','LOCAL_GIT_REFERENCE_UNAVAILABLE')for v in failures)and any(v['code'] in ('MISSING_FILE','LOCAL_GIT_REFERENCE_UNAVAILABLE')for v in failures)else 'INVALID'
        coverage = self.documents.get('s03',{}).get('quality',{}).get('frozen_rust_core',{})
        historical = None
        if coverage:
            historical = dict(measurement_slice='R15-S03',statement_percent=format(coverage['statement_percent'],'.2f'),branch_percent=format(coverage['branch_percent'],'.2f'),llvm_warnings=coverage['llvm_warnings'],source='pinned acceptance record; not a new measurement')
        return dict(format='NEX-R15-LOCAL-EVIDENCE-REVIEW',schema_version='1.0',local_evidence_status=status,operating_status=dict(r15_s02='INCOMPLETE',r15_s03='OPERATING_ACCEPTANCE_DEFERRED',r15_s04='NOT_READY'),production_authorization=False,acceptance_status_changed=False,network_verification_performed=False,operating_references_resolved=False,runtime_or_provider_executed=False,oracle_commit=ORACLE,core_commit=CORE,parity_lock_sha256=PARITY,inventory_counts=dict(sorted(self.groups.items())),checks=public,findings=failures,missing_operating_evidence=[dict(item=v,status='NOT_ESTABLISHED_BY_QUALIFIED_LOCAL_RECORDS')for v in GAPS],original_binary_cache_missing=missing,historical_rust_coverage=historical,ci_evidence_scope='PINNED_HISTORICAL_RECORDS_ONLY; current remote CI was not queried',new_quality_runs=0,new_coverage_collections=0,new_ci_runs=0)


def review(platform_root,nsl_root):
    return Reviewer(LocalRepository(platform_root),LocalRepository(nsl_root)).run()


def write_report(root, name, raw):
    """Explicit report output only; no source/config overwrite or link traversal."""
    relative(name)
    if not name.startswith('reports/r15-local-evidence/') or not name.endswith('.json'):raise ReviewError('OUTPUT_LOCATION_REJECTED')
    path = Path(root).resolve()
    try:
        for part in name.split('/')[:-1]:
            path = path / part
            if path.is_symlink() or path.is_junction():raise ReviewError('OUTPUT_LOCATION_REJECTED')
            path.mkdir(exist_ok=True)
        destination = path / name.split('/')[-1]
        if destination.is_symlink() or destination.is_junction() or (destination.exists()and not destination.is_file()):raise ReviewError('OUTPUT_LOCATION_REJECTED')
        fd, temporary = tempfile.mkstemp(prefix='.review-',dir=path)
        try:
            with os.fdopen(fd,'wb')as stream:stream.write(raw+b'\n')
            os.replace(temporary,destination)
        finally:
            if Path(temporary).exists():Path(temporary).unlink()
    except ReviewError:raise
    except OSError:raise ReviewError('REPORT_WRITE_ERROR')from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform-root',type=Path,default=Path(__file__).resolve().parents[2])
    parser.add_argument('--nsl-root',type=Path,required=True)
    parser.add_argument('--output',help='Optional relative reports/r15-local-evidence/*.json path')
    args = parser.parse_args(argv)
    try:
        if args.output is not None:
            relative(args.output)
            if not args.output.startswith('reports/r15-local-evidence/')or not args.output.endswith('.json'):raise ReviewError('OUTPUT_LOCATION_REJECTED')
        result = review(args.platform_root,args.nsl_root);raw = canonical(result)
        if args.output is not None:write_report(args.platform_root,args.output,raw)
        sys.stdout.buffer.write(raw+b'\n')
        return 0 if result['local_evidence_status']=='CONSISTENT'else 1
    except ReviewError as error:
        sys.stdout.buffer.write(canonical(dict(error=error.code,production_authorization=False,operating_status=dict(r15_s02='INCOMPLETE',r15_s03='OPERATING_ACCEPTANCE_DEFERRED',r15_s04='NOT_READY')))+b'\n')
        return 2


if __name__ == '__main__':raise SystemExit(main())
