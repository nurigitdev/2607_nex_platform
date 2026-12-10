"""Synthetic fixtures are explicit unit inputs, never original live reports."""
import json
from pathlib import Path
from types import ModuleType

import pytest
from gb2_unit_inputs import synthetic_documents,bind_unit_inputs,gb2_unit_document_paths,ROOT,REPORT_NAMES,DATA_NAMES


def test_documents_are_deterministic_coherent_and_separate_from_live_evidence():
    before={name:(ROOT/'reports/live'/name).read_bytes() if (ROOT/'reports/live'/name).exists() else None for name in REPORT_NAMES.values()}
    first=synthetic_documents();second=synthetic_documents()
    assert first==second
    assert len(first['reports'])==7 and len(first['data'])==6
    assert all(value.get('fixture_kind')=='SYNTHETIC_UNIT_ONLY_NOT_LIVE_EVIDENCE' for name,value in first['reports'].items() if name!=REPORT_NAMES['artifact'])
    assert first['reports'][REPORT_NAMES['p_m']]['admission']['provider_calls']==0
    assert first['reports'][REPORT_NAMES['p_p']]['freeze']['new_provider_calls']==0
    for name,old in before.items():
        path=ROOT/'reports/live'/name
        assert (path.read_bytes()if path.exists()else None)==old
    first['reports'][REPORT_NAMES['p_k']]['status']='MUTATED'
    assert second['reports'][REPORT_NAMES['p_k']]['status']=='PASS'


def test_input_binding_is_opt_in_and_output_paths_are_preserved(gb2_unit_document_paths,monkeypatch):
    root=gb2_unit_document_paths
    runner=ModuleType('run_gb2_s20qp_unit')
    original=ROOT/'reports/live'/REPORT_NAMES['p_k']
    runner.SOURCE_PATH=original;runner.OUTPUT_PATH=original
    module=ModuleType('unit_fixture_consumer');module.smoke=runner
    with pytest.MonkeyPatch.context()as owned:
        bind_unit_inputs(module,owned,root)
        assert runner.SOURCE_PATH==root/'reports'/original.name
        assert runner.OUTPUT_PATH==original
        monkeypatch.setattr(runner,'test_only',True,raising=False);monkeypatch.undo()
        assert runner.SOURCE_PATH.is_relative_to(root)
    assert runner.SOURCE_PATH==original and runner.OUTPUT_PATH==original
    assert json.loads((root/'reports'/REPORT_NAMES['artifact']).read_bytes())['fixture_only']is True
    assert (root/'UNIT_ONLY.txt').is_file()


def test_artifact_placeholder_remains_rejected_by_real_admission():
    from nex_runtime.model_artifact_revision import admit_model_artifact_revision_evidence,ModelArtifactRevisionError
    with pytest.raises(ModelArtifactRevisionError):
        admit_model_artifact_revision_evidence(synthetic_documents()['reports'][REPORT_NAMES['artifact']])
