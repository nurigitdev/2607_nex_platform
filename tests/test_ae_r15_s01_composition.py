"""Host-selected admission and composition have no production default routing."""
from dataclasses import replace
from types import SimpleNamespace
import sys
import pytest
from nex_nsl_primary_host import NativePrimaryError
import nex_nsl_primary_admission as a
from test_r15_s01_host_bundle import admission_fixture
from test_ae_r15_s01_native_planning import admission,planned

@pytest.mark.parametrize('osname,machine,target',[('linux','x86_64','x86_64-unknown-linux-gnu'),('win32','AMD64','x86_64-pc-windows-msvc')])
def test_verified_admission_selects_only_matching_executable(tmp_path,monkeypatch,osname,machine,target):
    import nsl_native_primary_bundle as b
    entry,dirs,data=admission_fixture(tmp_path)
    monkeypatch.setattr(a.sys,'platform',osname);monkeypatch.setattr(a.platform,'machine',lambda:machine)
    loaded=a.load_native_primary(environment='test',entry=entry,expected_sha256=b.sha(entry.read_bytes()),bundles=dirs)
    assert loaded.executable==dirs[target]/b.TARGETS[target]
    assert loaded.source_commit==data['source']['commit']

@pytest.mark.parametrize('kind',['environment','digest','platform'])
def test_admission_failures_are_safe_and_cannot_construct_worker(tmp_path,monkeypatch,kind):
    import nsl_native_primary_bundle as b
    entry,dirs,_=admission_fixture(tmp_path)
    if kind=='platform':monkeypatch.setattr(a.sys,'platform','other')
    with pytest.raises(NativePrimaryError):a.load_native_primary(environment='production'if kind=='environment'else'test',entry=entry,expected_sha256='0'*64 if kind=='digest'else b.sha(entry.read_bytes()),bundles=dirs)

def test_composition_verifies_pins_before_constructing_ports(tmp_path,monkeypatch):
    from nex_ae_api import nsl_native_primary_composition as c
    from datetime import UTC,datetime
    plan=admission();d=plan.descriptor
    admitted=a.AdmittedNativePrimary('test',d['host_admission_sha256'],d['producer_commit'],tmp_path/'host','sha256:'+'a'*64)
    store=SimpleNamespace(binding=dict(admission_sha256=d['host_admission_sha256'],tenant_id=d['tenant_id'],subject_id=d['subject_id']))
    snapshots=SimpleNamespace(current=lambda:None)
    calls=[]
    def constructor(**kw):calls.append(kw);return SimpleNamespace(**kw)
    for name in ('NativeResultDelivery','NativePrimaryService','NativePrimaryWorker','PythonReplayObserver'):monkeypatch.setattr(c,name,constructor)
    kw=dict(environment='test',admission=admitted,planning=plan,store=store,snapshots=snapshots,nso_bytes=b'',catalog={},frame_factory=None,dispatch=None,prepare_resume=None,provider_dispatched=None,jobs=None,engine=None,clock=lambda:datetime.now(UTC))
    worker,delivery=c.compose_native_primary(**kw)
    assert worker.resolve_delivery(None) is delivery and worker.resolve_service(None).compare is True
    assert worker.clock().endswith('+00:00')
    assert not hasattr(delivery,'dispatch')and not hasattr(delivery,'prepare_resume')
    for changed in (dict(environment='production'),dict(admission=None),dict(admission=replace(admitted,source_commit='f'*40))):
        before=len(calls)
        with pytest.raises(NativePrimaryError):c.compose_native_primary(**(kw|changed))
        assert len(calls)==before

@pytest.mark.parametrize('changes',[dict(schema_version='other'),dict(capability_id='bad'),dict(skill_version='a b'),dict(semantic_hash='bad')])
def test_planning_admission_rejects_malformed_version_name_and_hash(changes):
    with pytest.raises(NativePrimaryError):admission(**changes)

def test_planning_checks_exact_snapshot_execution_and_compiler_lineage():
    from copy import deepcopy
    from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
    p,intent,context,snap,plan,validation,compiled=planned()
    bad=deepcopy(snap);bad['tenant_id']='other';bad.pop('snapshot_hash');bad['snapshot_hash']=semantic_sha256_hash_ref(bad)
    with pytest.raises(NativePrimaryError):p.validate_snapshot(bad)
    bad=deepcopy(intent);bad['execution_id']='different'
    with pytest.raises(NativePrimaryError):p.plan(work_intent=bad,agent_context=context,capability_snapshot=snap)
    bad=deepcopy(context);bad['identity']['subject_id']='other'
    with pytest.raises(NativePrimaryError):p.compile(agent_plan=plan,validation_result=validation,agent_context=bad,capability_snapshot=snap)
    bad=deepcopy(compiled);bad['compiler_version']='other';bad.pop('executable_plan_hash');bad['executable_plan_hash']=semantic_sha256_hash_ref(__import__('nex_ae_api.executable_plans',fromlist=['executable_plan_semantic_projection']).executable_plan_semantic_projection(bad))
    with pytest.raises(NativePrimaryError):p.validate_compiled(bad)
