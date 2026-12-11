"""Versioned native planning admission; SQLite lineage is a unit fixture only."""
from copy import deepcopy
from hashlib import sha256
import json
import pytest
from sqlalchemy import text
from nex_nsl_primary_host import NativePrimaryError
from nex_runtime.semantic_hashes import canonical_json,semantic_sha256_hash_ref
from nex_ae_api.nsl_native_primary_planning import NativePlanningAdmission,ADMISSION_VERSION,BINDING_VERSION,PROFILE
from nex_ae_api.planning_capabilities import validate_local_skill_binding,validate_capability_snapshot_contract,CapabilitySnapshotError
from nex_ae_api.executable_plans import validate_executable_plan_contract,SqlAlchemyExecutablePlanRepository,ExecutablePlanError
from test_nex_ae_executable_plans import _planning_inputs,_factory,NOW,PLAN_ID,SNAPSHOT_ID,VALIDATION_ID,EXECUTABLE_PLAN_ID,STEP_1_ID,TENANT


def admission(**changes):
    d=dict(schema_version=ADMISSION_VERSION,environment='test',tenant_id=TENANT,subject_id='subject-1',capability_id='AE.NATIVE.READ',skill_id='AE.NATIVE.READ',skill_version='1.0.0',semantic_hash='sha256:'+'1'*64,package_hash='sha256:'+'2'*64,host_admission_sha256='3'*64,producer_commit='4'*40,language_version='0.1',ir_version='1.0',operation_semantics='READ',input_contract_ref='contract://nex/ae/native-input/v1',trust_policy_id='native-test')
    d.update(changes)
    return NativePlanningAdmission(environment=d['environment'],descriptor=d,expected_sha256=sha256(canonical_json(d).encode()).hexdigest(),authorize=lambda:None)


def planned(a=None):
    a=a or admission();intent,ctx,_,_,_=_planning_inputs()
    snap=a.snapshot(snapshot_id=SNAPSHOT_ID,version=1,created_at=NOW)
    plan=a.plan(work_intent=intent,agent_context=ctx,capability_snapshot=snap,agent_plan_id=PLAN_ID)
    validation=a.validate(agent_plan=plan,work_intent=intent,agent_context=ctx,capability_snapshot=snap,validation_result_id=VALIDATION_ID,validated_at=NOW)
    assert validation['status']=='VALID'
    compiled=a.compile(agent_plan=plan,validation_result=validation,agent_context=ctx,capability_snapshot=snap,executable_plan_id=EXECUTABLE_PLAN_ID,id_factory=lambda:STEP_1_ID,compiled_at=NOW)
    return a,intent,ctx,snap,plan,validation,compiled


def test_native_capability_real_planner_validation_compilation():
    a,_,_,snap,_,_,p=planned()
    assert snap['schema_version']=='1.2' and p['schema_version']=='1.2'
    assert a.validate_compiled(p)==p
    step=p['steps'][0]
    assert step['skill_binding']['schema_version']==BINDING_VERSION
    assert step['skill_binding']['backend_profile']==PROFILE
    assert p['runtime_constraints']['max_auto_replan']==0
    assert step['step_contract_hash']==semantic_sha256_hash_ref({k:v for k,v in step.items()if k not in('executable_step_id','step_contract_hash')})
    for validate,value,error in ((validate_local_skill_binding,a.binding(),CapabilitySnapshotError),(validate_capability_snapshot_contract,snap,CapabilitySnapshotError),(validate_executable_plan_contract,p,ExecutablePlanError)):
        with pytest.raises(error): validate(value)


@pytest.mark.parametrize('key,value',[('backend_profile','NSL_V01_IN_PROCESS'),('schema_version','1.0'),('skill_id','AE.OTHER'),('exact_skill_version','2'),('skill_semantic_hash','sha256:'+'9'*64),('package_hash','sha256:'+'9'*64),('host_admission_sha256','9'*64),('planning_admission_sha256','9'*64),('tenant_id','other'),('subject_id','other'),('producer_commit','9'*40),('language_version','0.2'),('ir_version','1.1'),('operation_semantics','WRITE')])
def test_binding_rejects_every_changed_identity(key,value):
    a=admission();v=a.binding();v[key]=value
    with pytest.raises(NativePrimaryError)as caught: a.validate_binding(v)
    assert caught.value.path=='$.planning.binding'


@pytest.mark.parametrize('env',['production','staging_live','development','',None])
def test_host_environment_cannot_be_enabled_by_wire(env):
    with pytest.raises(NativePrimaryError): admission(environment=env)


@pytest.mark.parametrize('changes',[{'language_version':'0.2'},{'ir_version':'1.1'},{'environment':'local_mock','operation_semantics':'WRITE'},{'host_admission_sha256':'A'*64},{'producer_commit':'abc'},{'skill_id':'bad'},{'skill_version':''},{'package_hash':'sha256:x'}])
def test_malformed_admission(changes):
    with pytest.raises(NativePrimaryError):admission(**changes)


def test_wrong_external_pin_and_mutable_descriptor_cannot_authorize():
    a=admission();d=a.descriptor
    with pytest.raises(NativePrimaryError): NativePlanningAdmission(environment='test',descriptor=d,expected_sha256='0'*64,authorize=lambda:None)
    d['subject_id']='changed'
    assert a.descriptor['subject_id']=='subject-1'
    assert a.binding()['subject_id']=='subject-1'


def test_current_authority_is_rechecked():
    a=admission();d=a.descriptor;allowed=[True]
    def auth():
        if not allowed[0]: raise NativePrimaryError('$.current_authority')
    a=NativePlanningAdmission(environment='test',descriptor=d,expected_sha256=a.sha256,authorize=auth)
    a.binding();allowed[0]=False
    with pytest.raises(NativePrimaryError):a.binding()


def test_wrong_principal_before_plan():
    a,intent,ctx,snap,*_=planned();ctx=deepcopy(ctx);ctx['identity']['subject_id']='wrong'
    with pytest.raises(NativePrimaryError)as c:a.plan(work_intent=intent,agent_context=ctx,capability_snapshot=snap)
    assert c.value.path=='$.planning.principal'


def test_exact_plan_and_native_binding_persist_through_real_repository():
    a,intent,ctx,snap,plan,validation,p=planned();f=_factory()
    with f.begin()as s:
        for table,column,id_value,hashcol,hash_value in [('ae_capability_snapshot','capability_snapshot_id',SNAPSHOT_ID,'snapshot_hash',snap['snapshot_hash']),('ae_agent_plan','agent_plan_id',PLAN_ID,'plan_hash',plan['plan_hash']),('ae_plan_validation','validation_result_id',VALIDATION_ID,'result_hash',validation['result_hash'])]:
            s.execute(text(f'UPDATE {table} SET {hashcol}=:hash WHERE {column}=:id'),dict(hash=hash_value,id=id_value))
    repo=SqlAlchemyExecutablePlanRepository(f,binding_validator=a.validate_binding)
    assert repo.save(tenant_id=TENANT,executable_plan=a.validate_compiled(p))==p
    assert repo.get(tenant_id=TENANT,executable_plan_id=EXECUTABLE_PLAN_ID)==p
    rows=repo.list_steps(tenant_id=TENANT,executable_plan_id=EXECUTABLE_PLAN_ID)
    binding=rows[0]['skill_binding_json'] if 'skill_binding_json' in rows[0] else rows[0]['skill_binding']
    if isinstance(binding,str):binding=json.loads(binding)
    assert binding==a.binding()
    with pytest.raises(ExecutablePlanError):SqlAlchemyExecutablePlanRepository(f).get(tenant_id=TENANT,executable_plan_id=EXECUTABLE_PLAN_ID)


def test_write_explicit_operation_and_ir11():
    a=admission(operation_semantics='WRITE',language_version='0.2',ir_version='1.1')
    assert planned(a)[-1]['steps'][0]['skill_binding']['operation_semantics']=='WRITE'
    with pytest.raises(NativePrimaryError):a.validate_binding(a.binding(),operation_semantics='READ')
