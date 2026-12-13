"""Offline review never promotes operating state or executes inspected inputs."""
from copy import deepcopy
from decimal import Decimal
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
import review_r15_local_evidence as m

ROOT = Path(__file__).resolve().parents[1]
NSL = Path(os.environ.get('NEX_LOCAL_EVIDENCE_NSL_ROOT','/ddrive/2608_nsl'))


class Recorded:
    def __init__(self, real):
        self.real=real;self.files={};self.trees={};self.objects={}
    def file(self,name):
        if name not in self.files:
            try:self.files[name]=self.real.file(name)
            except m.ReviewError as e:self.files[name]=e
        value=self.files[name]
        if isinstance(value,Exception):raise value
        return value
    def tree(self,commit,prefixes):
        key=(commit,tuple(prefixes))
        if key not in self.trees:self.trees[key]=self.real.tree(commit,prefixes)
        return self.trees[key]
    def object(self,oid,size):
        if oid not in self.objects:self.objects[oid]=self.real.object(oid,size)
        return self.objects[oid]


@pytest.fixture(scope='module')
def snapshot():
    p,n=Recorded(m.LocalRepository(ROOT)),Recorded(m.LocalRepository(NSL))
    r=m.Reviewer(p,n).run();assert r['local_evidence_status']=='CONSISTENT'
    return p,n,r


def clone(snapshot):
    a,b,_=snapshot
    def copy(real):
        v=Recorded(None);v.files=dict(real.files);v.trees=dict(real.trees);v.objects=dict(real.objects);return v
    return copy(a),copy(b)


def blocked(report):
    assert report['operating_status']==dict(r15_s02='INCOMPLETE',r15_s03='OPERATING_ACCEPTANCE_DEFERRED',r15_s04='NOT_READY')
    assert report['production_authorization']is False and report['acceptance_status_changed']is False
    assert report['network_verification_performed']is False and report['operating_references_resolved']is False
    assert report['runtime_or_provider_executed']is False and len(report['missing_operating_evidence'])==7


def test_real_qualified_tree_is_consistent_but_operating_work_stays_missing(snapshot):
    report=snapshot[2];blocked(report)
    assert report['inventory_counts']['original-locks']==56
    assert report['inventory_counts']['read:x86_64-unknown-linux-gnu']==701
    assert report['inventory_counts']['watch']==13
    assert report['historical_rust_coverage']['statement_percent']=='99.00'
    assert report['historical_rust_coverage']['branch_percent']=='98.03'
    p,n=clone(snapshot);assert m.canonical(m.Reviewer(p,n).run())==m.canonical(report)


@pytest.mark.parametrize('which',list(m.PINS))
def test_tampered_pin_never_becomes_operating_acceptance(snapshot,which):
    p,n=clone(snapshot);repo,path,_=m.PINS[which];target=p if repo=='platform'else n
    target.files[path]=b'{"status":"PASS","production_admission":true,"secret":"Bearer never disclose"}'
    report=m.Reviewer(p,n).run();blocked(report)
    assert report['local_evidence_status']=='INVALID'
    assert any(v['code']=='HASH_MISMATCH'for v in report['findings'])
    assert b'never disclose'not in m.canonical(report)


@pytest.mark.parametrize('which',['oracle','parity','s02','s03','parent','read'])
def test_missing_required_pin_is_incomplete_not_pass(snapshot,which):
    p,n=clone(snapshot);repo,path,_=m.PINS[which];(p if repo=='platform'else n).files[path]=m.ReviewError('MISSING_FILE')
    report=m.Reviewer(p,n).run();blocked(report)
    assert report['local_evidence_status']=='INCOMPLETE'


def test_manifest_hash_drift_and_missing_source_are_findings(snapshot):
    p,n=clone(snapshot)
    path=next(k for k in p.files if k.endswith('limited-read-manifest.json'))
    p.files[path]=b'{}';report=m.Reviewer(p,n).run();assert report['local_evidence_status']=='INVALID'
    p,n=clone(snapshot);p.files['services/_shared/nex_nsl_read_host.py']=m.ReviewError('MISSING_FILE')
    report=m.Reviewer(p,n).run();assert report['local_evidence_status']=='INCOMPLETE';blocked(report)


def test_optional_binary_absence_is_reported_without_remote_download(snapshot):
    p,n=clone(snapshot)
    for name in list(p.files):
        if name.startswith('reports/'):p.files[name]=m.ReviewError('MISSING_FILE')
    report=m.Reviewer(p,n).run();assert report['local_evidence_status']=='CONSISTENT'and report['original_binary_cache_missing']==4
    blocked(report)
    p,n=clone(snapshot);name=next(k for k in p.files if k.startswith('reports/'));p.files[name]=b'tampered binary'
    report=m.Reviewer(p,n).run();assert report['local_evidence_status']=='INVALID'


def test_scope_assertions_use_exact_types_and_never_upgrade_flags():
    r=m.Reviewer(None,None);r.documents={'s':dict(enabled=1,nested=dict(status='PASS'))}
    r.require('s','enabled',True);r.require('s','missing',None);r.require('s','nested.status','READY')
    assert len(r.findings)==3


@pytest.mark.parametrize('path',['','../secret','a/../b','/root/a','C:/secret','a\\b','https://host/x','a//b','a/./b','a\x00b','a\nb','a'*513])
def test_reference_paths_cannot_escape_or_resolve_external_inputs(path):
    with pytest.raises(m.ReviewError):m.relative(path)


@pytest.mark.parametrize('raw,code',[
 (b'', 'JSON_BYTES_LIMIT'),(b'[]','JSON_OBJECT_REQUIRED'),(b'{"x":1,"x":2}','JSON_DUPLICATE_KEY'),
 (b'{"x":NaN}','JSON_NONFINITE_NUMBER'),(b'{"x":Infinity}','JSON_NONFINITE_NUMBER'),
 (b'\xff','INVALID_JSON'),(b'{','INVALID_JSON'),(b'{"x":'+b'1'*4301+b'}','INVALID_JSON'),
 (b'['*150+b'0'+b']'*150,'JSON_STRUCTURE_LIMIT'),
])
def test_bounded_json_rejects_ambiguous_or_malformed_input(raw,code):
    with pytest.raises(m.ReviewError)as e:m.decode(raw)
    assert e.value.code==code


def test_evidence_decimals_are_exact_and_limits_are_inclusive(monkeypatch):
    raw=b'{"percent":98.03}';assert m.decode(raw)['percent']==Decimal('98.03')
    monkeypatch.setattr(m,'JSON_LIMIT',len(raw));assert m.decode(raw)
    with pytest.raises(m.ReviewError):m.decode(raw+b' ')
    monkeypatch.setattr(m,'JSON_LIMIT',2_097_152)
    value={str(i):i for i in range(100_000)}
    with pytest.raises(m.ReviewError)as e:m.decode(json.dumps(value).encode())
    assert e.value.code=='JSON_STRUCTURE_LIMIT'


def test_invalid_json_document_and_conflicting_expectations_are_separate():
    p=SimpleNamespace(file=lambda _:b'[]');r=m.Reviewer(p,None)
    assert r.document('x','platform','e.json',m.sha(b'[]'))is None
    assert r.findings[0]['code']=='JSON_OBJECT_REQUIRED'
    r.checked('platform','e.json','f'*64)
    assert r.findings[-1]['code']=='CONFLICTING_EXPECTED_DIGEST'


@pytest.mark.parametrize('values,count',[({},0),({'x':'a'*64},2),({'../secret':'a'*64},1),({'x':'bad'},1),({'x':'a'*64},m.MAX_FILES+1)])
def test_invalid_inventory_is_refused_before_reading(values,count):
    def forbidden(_):pytest.fail('unsafe inventory reached filesystem')
    r=m.Reviewer(SimpleNamespace(file=forbidden),None);r.inventory('synthetic',values,count)
    assert r.findings


def test_files_are_bounded_regular_and_unlinked(tmp_path,monkeypatch):
    r=m.LocalRepository(tmp_path)
    with pytest.raises(m.ReviewError)as e:r.file('missing');
    assert e.value.code=='MISSING_FILE'
    (tmp_path/'dir').mkdir()
    with pytest.raises(m.ReviewError)as e:r.file('dir')
    assert e.value.code=='NOT_REGULAR_FILE'
    path=tmp_path/'a';path.write_bytes(b'ab');monkeypatch.setattr(m,'FILE_LIMIT',2)
    assert r.file('a')==b'ab'
    path.write_bytes(b'abc')
    with pytest.raises(m.ReviewError)as e:r.file('a')
    assert e.value.code=='FILE_BYTES_LIMIT'
    path.write_bytes(b'');assert r.file('a')==b''
    path.write_bytes(b'ab');r.remaining_bytes=1
    with pytest.raises(m.ReviewError)as e:r.file('a')
    assert e.value.code=='READ_BUDGET_EXCEEDED'


def test_source_link_and_output_link_never_follow_target(tmp_path):
    outside=tmp_path/'outside';outside.write_bytes(b'protected')
    root=tmp_path/'repo';root.mkdir();(root/'link').symlink_to(outside)
    with pytest.raises(m.ReviewError)as e:m.LocalRepository(root).file('link')
    assert e.value.code=='UNSAFE_LOCAL_LINK'and outside.read_bytes()==b'protected'
    (root/'reports').symlink_to(tmp_path,target_is_directory=True)
    with pytest.raises(m.ReviewError):m.write_report(root,'reports/r15-local-evidence/result.json',b'{}')
    assert outside.read_bytes()==b'protected'


def test_output_is_confined_atomic_and_repeatable(tmp_path):
    root=tmp_path/'repo';root.mkdir()
    for name in ('deployment/config.json','../result.json','reports/other/result.json','reports/r15-local-evidence/a.yaml'):
        with pytest.raises(m.ReviewError):m.write_report(root,name,b'{}')
    name='reports/r15-local-evidence/result.json'
    m.write_report(root,name,b'{"a":1}');m.write_report(root,name,b'{"a":2}')
    assert (root/name).read_bytes()==b'{"a":2}\n'
    assert not list((root/name).parent.glob('.review-*'))
    (root/'reports/r15-local-evidence/link.json').symlink_to(root/name)
    with pytest.raises(m.ReviewError):m.write_report(root,'reports/r15-local-evidence/link.json',b'{}')


def test_git_is_plumbing_only_with_transport_blocked(tmp_path,monkeypatch):
    calls=[]
    def run(args,**kwargs):
        calls.append((args,kwargs));return SimpleNamespace(returncode=0,stdout=b'local',stderr=b'')
    monkeypatch.setattr(m.subprocess,'run',run);r=m.LocalRepository(tmp_path);assert r.git('cat-file','blob','a'*40)==b'local'
    args,kw=calls[0]
    assert 'protocol.allow=never'in args and kw['env']['GIT_NO_LAZY_FETCH']=='1'and kw['env']['GIT_ALLOW_PROTOCOL']==''and kw['env']['GIT_TERMINAL_PROMPT']=='0'
    for failure in (SimpleNamespace(returncode=1,stdout=b'',stderr=b'Bearer do not echo'),OSError('secret'),subprocess.TimeoutExpired('git',15)):
        def broken(*_,**__):
            if isinstance(failure,Exception):raise failure
            return failure
        monkeypatch.setattr(m.subprocess,'run',broken)
        with pytest.raises(m.ReviewError)as e:r.git('cat-file','blob','a'*40)
        assert e.value.code=='LOCAL_GIT_REFERENCE_UNAVAILABLE'


def test_git_tree_and_object_size_guards(tmp_path,monkeypatch):
    r=m.LocalRepository(tmp_path);oid='a'*40
    good=f'100644 blob {oid} 0\trust/empty.rs\0'.encode()
    monkeypatch.setattr(r,'git',lambda *_:good);assert r.tree(m.NSL_SOURCE,('rust',))=={'rust/empty.rs':(oid,0)}
    for data in (b'',good+good,good.replace(b'100644',b'120000'),good.replace(b'blob',b'tree'),good.replace(b'rust/empty',b'other/empty'),good.replace(b'0\t',str(m.FILE_LIMIT+1).encode()+b'\t'),b'bad\0',good.replace(oid.encode(),b'invalid')):
        monkeypatch.setattr(r,'git',lambda *_,v=data:v)
        with pytest.raises(m.ReviewError):r.tree(m.NSL_SOURCE,('rust',))
    monkeypatch.setattr(r,'git',lambda *_:good);monkeypatch.setattr(m,'TREE_LIMIT',0)
    larger=good.replace(b' 0\t',b' 1\t');monkeypatch.setattr(r,'git',lambda *_:larger)
    with pytest.raises(m.ReviewError):r.tree(m.NSL_SOURCE,('rust',))
    monkeypatch.setattr(r,'git',lambda *_:b'x')
    with pytest.raises(m.ReviewError):r.object(oid,2)
    for obj,size in [('unsafe',1),(oid,True),(oid,-1),(oid,m.FILE_LIMIT+1)]:
        with pytest.raises(m.ReviewError):r.object(obj,size)
    assert r.object(oid,1)==b'x'


def test_missing_git_objects_never_trigger_fetch_in_reviewer(snapshot):
    p,n=clone(snapshot)
    n.tree=lambda *_:(_ for _ in ()).throw(m.ReviewError('LOCAL_GIT_REFERENCE_UNAVAILABLE'))
    report=m.Reviewer(p,n).run();assert report['local_evidence_status']=='INCOMPLETE';blocked(report)


def test_cli_returns_consistency_not_operating_pass(snapshot,tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(m,'review',lambda *_:deepcopy(snapshot[2]))
    assert m.main(['--nsl-root',str(NSL),'--platform-root',str(tmp_path),'--output','reports/r15-local-evidence/result.json'])==0
    output=capsys.readouterr().out
    assert (tmp_path/'reports/r15-local-evidence/result.json').read_bytes()==output.encode('utf-8')
    r=json.loads(output);blocked(r)
    assert m.main(['--nsl-root',str(NSL),'--output','deployment/production.json'])==2
    assert json.loads(capsys.readouterr().out)['error']=='OUTPUT_LOCATION_REJECTED'
    invalid=deepcopy(snapshot[2]);invalid['local_evidence_status']='INVALID';monkeypatch.setattr(m,'review',lambda *_:invalid)
    assert m.main(['--nsl-root',str(NSL)])==1
    blocked(json.loads(capsys.readouterr().out))


def test_cli_smoke_has_one_json_result_and_no_writes_by_default(tmp_path):
    command=[sys.executable,'-I','-B',str(ROOT/'scripts/quality/review_r15_local_evidence.py'),'--platform-root',str(ROOT),'--nsl-root',str(NSL)]
    first=subprocess.run(command,capture_output=True,timeout=180);second=subprocess.run(command,capture_output=True,timeout=180)
    assert first.returncode==second.returncode==0 and not first.stderr and not second.stderr
    assert first.stdout==second.stdout and first.stdout.endswith(b'\n')and not first.stdout.endswith(b'\r\n');blocked(json.loads(first.stdout))


def test_unavailable_root_is_a_controlled_cli_error(tmp_path,monkeypatch,capsys):
    with pytest.raises(m.ReviewError)as e:m.LocalRepository(tmp_path/'missing')
    assert e.value.code=='LOCAL_ROOT_UNAVAILABLE'
    original=Path.resolve
    def broken(path,*args,**kw):
        if path.name=='loop':raise RuntimeError('private path')
        return original(path,*args,**kw)
    monkeypatch.setattr(Path,'resolve',broken)
    with pytest.raises(m.ReviewError):m.LocalRepository(tmp_path/'loop')
    monkeypatch.setattr(sys,'argv',['review','--platform-root',str(ROOT),'--nsl-root',str(tmp_path/'missing')])
    import runpy
    with pytest.raises(SystemExit)as e:runpy.run_path(str(ROOT/'scripts/quality/review_r15_local_evidence.py'),run_name='__main__')
    assert e.value.code==2
    blocked_status=json.loads(capsys.readouterr().out)['operating_status'];assert blocked_status['r15_s04']=='NOT_READY'


def test_file_io_failures_and_growth_are_controlled(tmp_path,monkeypatch):
    p=tmp_path/'a';p.write_bytes(b'x');r=m.LocalRepository(tmp_path)
    def grow(*_,**__):return io.BytesIO(b'xx')
    monkeypatch.setattr(Path,'open',grow)
    with pytest.raises(m.ReviewError)as e:r.file('a')
    assert e.value.code=='FILE_CHANGED_DURING_READ'
    r.remaining_bytes=1
    with pytest.raises(m.ReviewError)as e:r.file('a')
    assert e.value.code=='READ_BUDGET_EXCEEDED'
    r.remaining_bytes=100
    monkeypatch.setattr(m,'FILE_LIMIT',1)
    with pytest.raises(m.ReviewError)as e:r.file('a')
    assert e.value.code=='FILE_BYTES_LIMIT'
    def denied(*_,**__):raise PermissionError('Bearer not for output')
    monkeypatch.setattr(Path,'open',denied)
    with pytest.raises(m.ReviewError)as e:r.file('a')
    assert e.value.code=='LOCAL_READ_ERROR'


def test_output_failure_preserves_previous_report_and_removes_temp(tmp_path,monkeypatch):
    name='reports/r15-local-evidence/r.json';m.write_report(tmp_path,name,b'old')
    def denied(*_,**__):raise PermissionError('do not disclose')
    monkeypatch.setattr(m.os,'replace',denied)
    with pytest.raises(m.ReviewError)as e:m.write_report(tmp_path,name,b'new')
    assert e.value.code=='REPORT_WRITE_ERROR'and (tmp_path/name).read_bytes()==b'old\n'
    assert not list((tmp_path/name).parent.glob('.review-*'))


@pytest.mark.parametrize('kind,fault',[('read','target'),('read','missing_field'),('read','inventory'),('read','binary'),('parent','target'),('read','null_inventory')])
def test_semantic_inventory_controls_remain_strict_after_hash_layer(snapshot,kind,fault,monkeypatch):
    p,n=clone(snapshot);r=m.Reviewer(p,n);original=r.document
    def document(name,*args):
        v=original(name,*args)
        if name==kind and fault in ('target','missing_field'):
            v=deepcopy(v)
            if fault=='target':v['targets'].pop(m.TARGETS[0])
            else:del v['targets'][m.TARGETS[0]]['manifest_sha256']
            r.documents[name]=v
        if name==kind+':'+m.TARGETS[1]and fault not in ('target','missing_field'):
            v=deepcopy(v)
            if fault=='inventory':
                first=next(iter(v['source_files_sha256']));v['source_files_sha256'][first]='f'*64
            elif fault=='binary':v['binary']['sha256']='f'*64
            else:v['source_files_sha256']=None
            r.documents[name]=v
        return v
    monkeypatch.setattr(r,'document',document)
    report=r.run();blocked(report);assert report['local_evidence_status']=='INVALID'


def test_inventory_count_and_decimal_parser_failure_boundaries(tmp_path,monkeypatch):
    r=m.LocalRepository(tmp_path);row=b'100644 blob '+b'a'*40+b' 1\trust/x\0'
    monkeypatch.setattr(r,'git',lambda *_:row);monkeypatch.setattr(m,'MAX_FILES',1);assert r.tree(m.NSL_SOURCE,('rust',))
    monkeypatch.setattr(r,'git',lambda *_:row+row.replace(b'rust/x',b'rust/y'))
    with pytest.raises(m.ReviewError):r.tree(m.NSL_SOURCE,('rust',))
    monkeypatch.setattr(r,'git',lambda *_:b'100644 blob '+b'a'*40+b' 1\t\xff\0')
    with pytest.raises(m.ReviewError):r.tree(m.NSL_SOURCE,('rust',))
    with pytest.raises(m.ReviewError):m.decode(b'['*2000+b'0'+b']'*2000)


@pytest.mark.parametrize('trapped',[True,False])
def test_extreme_json_exponent_cannot_become_nan_under_caller_context(trapped):
    from decimal import getcontext,InvalidOperation
    previous=getcontext().traps[InvalidOperation]
    try:
        getcontext().traps[InvalidOperation]=trapped
        with pytest.raises(m.ReviewError)as e:m.decode(b'{"x":1e999999999999999999999999}')
        assert e.value.code=='JSON_NUMBER_RANGE'
    finally:getcontext().traps[InvalidOperation]=previous


@pytest.mark.parametrize('root',['//server/share','\\\\server\\share','https://server/repository'])
def test_remote_root_syntax_is_rejected_before_filesystem_resolution(root,monkeypatch):
    def forbidden(*_,**__):pytest.fail('remote root reached filesystem resolution')
    monkeypatch.setattr(Path,'resolve',forbidden)
    with pytest.raises(m.ReviewError)as e:m.LocalRepository(root)
    assert e.value.code=='LOCAL_ROOT_REQUIRED'
