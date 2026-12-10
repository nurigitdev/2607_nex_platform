"""Explicit synthetic GB2 unit inputs; never installed as live evidence.

Only test modules importing ``isolated_gb2_inputs`` opt in. The fixture patches
input paths for their runner module and test helpers, not production validators,
output paths, provider ports, or any repository reports/live files.
"""
from copy import deepcopy
import json
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'scripts/smoke/data'
REPORT_NAMES = {
    'p_k':'gb2_ca00_s20qpk_profile_stability_equivalence_audit.json',
    'p_l':'gb2_ca00_s20qpl_canonical_profile_freeze.json',
    'p_m':'gb2_ca00_s20qpm_fresh_calibration_admission.json',
    'p_i':'gb2_ca00_s20qpi_answer_support_calibration_collection.json',
    'p_o':'gb2_ca00_s20qpo_canonical_threshold_admission.json',
    'p_p':'gb2_ca00_s20qpp_pre_holdout_freeze.json',
    'artifact':'gb2_s20qpi_qwen3_5_9b_revision.json',
}
INPUT_CONSTANTS = frozenset(('SOURCE_PATH','P_L_SOURCE_PATH','P_M_SOURCE_PATH','P_I_SOURCE_PATH',
    'P_O_SOURCE_PATH','P_P_SOURCE_PATH','DESIGN_PATH','FRESH_DESIGN_PATH','HOLDOUT_DESIGN_PATH','ARTIFACT_PATH'))
DATA_NAMES = (
    's136_answer_support_canonical_profile_v2_design.json',
    's136_answer_support_fresh_calibration_v1_design.json',
    's136_answer_support_holdout_one_shot_v1_design.json',
    's136_retrieval_package_calibration_v4.json',
    's136_answer_support_signal_v1_design.json',
    's136_answer_support_generation_profile_v1.json',
)


def synthetic_documents():
    """Construct deterministic test-only lineage without provider observations."""
    from nex_runtime.semantic_hashes import semantic_sha256_hash_ref as digest
    from nex_cx.retrieval_answer_support_canonical_profile import freeze_canonical_answer_support_profile
    from nex_cx.retrieval_answer_support_fresh_calibration import build_fresh_calibration_dataset,admit_fresh_calibration_dataset
    from nex_cx.retrieval_answer_support_holdout_freeze import freeze_holdout_one_shot_execution
    from check_retrieval_calibration_v4_dataset import check_retrieval_calibration_v4_dataset
    data={name:json.loads((DATA/name).read_bytes()) for name in DATA_NAMES}
    canonical=data[DATA_NAMES[0]];fresh=data[DATA_NAMES[1]];holdout=data[DATA_NAMES[2]]
    audit=dict(status='DIAGNOSED',decision='DISTINCT_PROFILES_FRESH_DESIGN_REQUIRED',equivalence_family_authorized=False,
        source_binding=dict(p_j_selection_hash='sha256:'+'1'*64),
        semantic_equivalence=dict(checks=dict(feature_dependency_sets_equal=False,counterfactual_responses_equivalent=False)),
        next_contract=dict(canonical_profile_design_required=True,fresh_calibration_evidence_required=True,holdout_access_permitted=False,runtime_activation_permitted=False))
    audit['audit_hash']=digest(audit)
    canonical['source_binding'].update(p_k_audit_hash=audit['audit_hash'],p_k_source_selection_hash=audit['source_binding']['p_j_selection_hash'])
    freeze=freeze_canonical_answer_support_profile(canonical,p_k_audit=audit)
    fresh['source_binding'].update(p_l_design_hash=freeze['design_hash'],p_l_freeze_hash=freeze['freeze_hash'],canonical_profile_hash=freeze['canonical_profile']['profile_hash'])
    dataset=build_fresh_calibration_dataset(fresh,p_l_freeze=freeze)
    admission=admit_fresh_calibration_dataset(dataset,design=fresh,p_l_freeze=freeze,predecessor_cases=data[DATA_NAMES[3]]['cases'])
    source=holdout['source_binding']
    binding=dict(provider_alias='general-llm-default',provider_type='vllm',model_revision=source['artifact_revision'],deployment_id='dgx-qwen3-5-9b-9116',request_profile_id='unit-request-profile',score_semantics_id='unit-bounded-ordinal')
    calibration=dict(calibration_schema_version='cx_answer_support_canonical_threshold_calibration.v1',status='CALIBRATION_THRESHOLD_CANDIDATE_ADMITTED',
        candidate=dict(status='CANDIDATE_NOT_ACTIVE',profile_id='answer-support-contradiction-aware-v2',profile_hash=source['canonical_profile_hash'],threshold=source['p_o_threshold']),
        binding=dict(calibration_design_hash=source['p_o_calibration_design_hash'],source_collection_hash=source['p_n_collection_hash'],artifact_evidence_hash=source['artifact_evidence_hash'],provider_binding=binding),
        oof_evaluation=dict(metrics=dict(false_ready_rate=0.0,ready_recall=1.0),package_auc=1.0),checks=dict(outer_folds=True,full_fit=True),holdout_access_permitted=False,runtime_activation_permitted=False)
    calibration['calibration_hash']=digest(calibration);source['p_o_calibration_hash']=calibration['calibration_hash']
    armed=freeze_holdout_one_shot_execution(p_o_calibration=calibration,dataset_manifest=check_retrieval_calibration_v4_dataset(),design=holdout,existing_receipt=None)
    wrapper=lambda **parts:dict(fixture_kind='SYNTHETIC_UNIT_ONLY_NOT_LIVE_EVIDENCE',status='PASS',**parts)
    reports={
        REPORT_NAMES['p_k']:wrapper(audit=audit),REPORT_NAMES['p_l']:wrapper(freeze=freeze),REPORT_NAMES['p_m']:wrapper(admission=admission),
        REPORT_NAMES['p_i']:wrapper(artifact_revision=source['artifact_revision'],artifact_evidence_hash=source['artifact_evidence_hash'],collection=dict(provider_binding=binding)),
        REPORT_NAMES['p_o']:wrapper(calibration=calibration),REPORT_NAMES['p_p']:wrapper(freeze=armed),
        REPORT_NAMES['artifact']:dict(status='UNIT_TEST_FIXTURE_NOT_ADMITTED',fixture_only=True),
    }
    return deepcopy(dict(data=data,reports=reports))


@pytest.fixture(scope='session')
def gb2_unit_document_paths(tmp_path_factory):
    root=tmp_path_factory.mktemp('synthetic-gb2-unit-inputs')
    docs=synthetic_documents()
    for group,values in docs.items():
        directory=root/group;directory.mkdir()
        for name,value in values.items():
            # Preserve the original dataset bytes used by the real manifest checker.
            raw=(DATA/name).read_bytes() if name==DATA_NAMES[3] else (json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
            (directory/name).write_bytes(raw)
    (root/'UNIT_ONLY.txt').write_text('Synthetic unit fixtures. No live observations, authorization, or operational acceptance.\n')
    return root


def bind_unit_inputs(module,monkeypatch,root):
    """Bind only opted-in test input paths, with automatic pytest restoration."""
    for name,value in list(vars(module).items()):
        if name in ('REPORT','LIVE') and isinstance(value,Path):
            monkeypatch.setattr(module,name,root/'reports')
        elif name=='DATA' and isinstance(value,Path):
            monkeypatch.setattr(module,name,root/'data')
        elif name in INPUT_CONSTANTS and isinstance(value,Path):
            for group in ('reports','data'):
                path=root/group/value.name
                if path.is_file():monkeypatch.setattr(module,name,path)
        elif isinstance(value,ModuleType) and value.__name__.startswith('run_gb2_s20qp'):
            for field,path in list(vars(value).items()):
                if field in INPUT_CONSTANTS and isinstance(path,Path):
                    for group in ('reports','data'):
                        candidate=root/group/path.name
                        if candidate.is_file():monkeypatch.setattr(value,field,candidate)


@pytest.fixture(autouse=True)
def isolated_gb2_inputs(request,gb2_unit_document_paths):
    # A test may call its own monkeypatch.undo(); fixture ownership must survive
    # that operation and still restore the original paths at fixture teardown.
    with pytest.MonkeyPatch.context() as patch:
        bind_unit_inputs(request.module,patch,gb2_unit_document_paths)
        yield


def synthetic_maintenance_pair():
    """Use existing synthetic operator inputs to bind a separate unit policy.

    The committed maintenance policy is never rewritten or paired with these
    documents. Its original integrity verification remains a separate test.
    """
    from test_nex_cx_retrieval_answer_support_policy_steady_state_continuation_closure import _sources,_design
    from run_gb2_s20qpas_answer_support_policy_steady_state_operations_continuation_closure import run_gb2_s20qpas_answer_support_policy_steady_state_continuation_closure,SMOKE_ENV
    from nex_runtime.semantic_hashes import semantic_sha256_hash_ref as digest
    report,receipt=_sources()
    closure=run_gb2_s20qpas_answer_support_policy_steady_state_continuation_closure(
        {SMOKE_ENV:'1'},design=_design(report,receipt),operator_review_report=report,operator_review_receipt=receipt)
    assert closure['status']=='PASS'
    path=ROOT/'services/nex-cx/nex_cx/data/answer_support_policy_controlled_steady_state_baseline_maintenance.v1.json'
    policy=json.loads(path.read_bytes())
    policy['source_binding'].update(source_closure_design_hash=closure['design_hash'],source_closure_hash=closure['closure_hash'],source_closure_report_document_hash=digest(closure),
        continuation_policy_hash=closure['continuation_policy_hash'],operations_profile_hash=closure['operations_profile_hash'],selected_policy_hash=closure['selected_policy_hash'])
    policy.pop('policy_hash');policy['policy_hash']=digest(policy)
    return deepcopy((closure,policy))
