"""Protected fixture setup; plans and compiled Steps use real service APIs."""
from datetime import UTC,datetime
from hashlib import sha256
import json
from uuid import uuid4
from sqlalchemy import text
from nex_ae_api.work_intent import build_work_intent_from_decision
from nex_ae_api.agent_plans import SqlAlchemyAgentPlanRepository
from nex_ae_api.plan_validation import SqlAlchemyPlanValidationRepository
from nex_ae_api.planning_capabilities import SqlAlchemyCapabilitySnapshotRepository
from nex_ae_api.executable_plans import SqlAlchemyExecutablePlanRepository
from nex_ae_api.nsl_native_primary_planning import NativePlanningAdmission,ADMISSION_VERSION
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref,canonical_json


def native_plan(env,case,*,authorize,host_admission='0'*64,producer='1'*40):
    sessions=env.sessions['ae']; stamp=datetime.now(UTC).isoformat(); execution,agent,trigger,interaction=(str(uuid4())for _ in range(4)); job=case['frame']['job']
    d=dict(schema_version=ADMISSION_VERSION,environment='test',tenant_id=env.tenant,subject_id=env.subject,capability_id=job['skill_id'],skill_id=job['skill_id'],skill_version=job['skill_version'],semantic_hash=job['expected_semantic_hash'],package_hash=case['frame']['artifact']['package_hash'],host_admission_sha256=host_admission,producer_commit=producer,language_version=case.get('language','0.2'),ir_version='1.0'if case.get('language')=='0.1'else'1.1',operation_semantics=case.get('operation_semantics','WRITE'),input_contract_ref='contract://nex/ae/native-primary-input/v1',trust_policy_id=case['frame']['artifact']['trust_evidence']['trust_policy_id'])
    admission=NativePlanningAdmission(environment='test',descriptor=d,expected_sha256=sha256(canonical_json(d).encode()).hexdigest(),authorize=authorize)
    intent=build_work_intent_from_decision(execution_id=execution,source_ref=interaction,actor_ref=env.subject,received_at=stamp,intent_decision=dict(intent_decision_schema_version='ae_intent_decision.v1',intent_label='NATIVE_DEV_TEST',execution_mode='GENERAL_ANSWER',confidence=1.0,raw_prompt_included=False,decision_hash='0'*64),input_context_hash=semantic_sha256_hash_ref(dict(source='protected fixture')))
    context=dict(schema_version='1.1',context_id=str(uuid4()),context_generation=1,execution_id=execution,work_intent_ref=dict(id=intent['work_intent_id'],version=1,hash=intent['intent_hash']),identity=dict(tenant_id=env.tenant,principal_id=env.subject),authority_ref='oa-current:'+env.subject,project_ref=None,resolved_entities=[],retrieval_refs=[],evidence_refs=[],conflicts=[],degradations=[],runtime_policy_ref=dict(policy_id='native-dev-test',rule_hash=semantic_sha256_hash_ref(dict(profile='DEV_TEST_RUST_PRIMARY'))))
    context['context_hash']=semantic_sha256_hash_ref(context)
    # Agent, admitted prompt WorkIntent and current context are fixture inputs.
    # Capability, logical plan, validation and executable plan are never SQL seeded.
    with sessions.begin()as s:
        s.execute(text("INSERT INTO ae_agent_identity(tenant_id,agent_id,agent_type,profile_ref,status,created_at,version) VALUES (:t,:a,'IA','agent-profile://nex/dev-test-native/v1','ACTIVE',:now,1)"),dict(t=env.tenant,a=agent,now=stamp))
        s.execute(text("INSERT INTO ae_agent_execution(tenant_id,agent_execution_id,agent_id,agent_type,principal_id,trigger_id,source_type,source_ref,legacy_interaction_id,state,phase,version,correlation_id,received_at,created_at,updated_at) VALUES (:t,:e,:a,'IA',:p,:trigger,'PROMPT',CAST(:i AS TEXT),CAST(:i AS UUID),'RUNNING','PLAN_VALIDATE',1,:corr,:now,:now,:now)"),dict(t=env.tenant,e=execution,a=agent,p=env.subject,trigger=trigger,i=interaction,corr='native-primary-'+execution,now=stamp))
        s.execute(text("INSERT INTO ae_work_intent(tenant_id,work_intent_id,intent_revision,agent_execution_id,source_ref,actor_ref,compatibility_execution_mode,work_class,intent_hash,intent_json,created_at) VALUES (:t,:id,1,:e,:i,:p,:mode,:wc,:h,CAST(:body AS JSONB),:now)"),dict(t=env.tenant,id=intent['work_intent_id'],e=execution,i=interaction,p=env.subject,mode=intent['compatibility_execution_mode'],wc=intent['work_class'],h=intent['intent_hash'],body=canonical_json(intent),now=stamp))
        s.execute(text("INSERT INTO ae_agent_context(tenant_id,context_id,context_generation,agent_execution_id,work_intent_id,work_intent_revision,work_intent_hash,principal_id,agent_id,workspace_id,conversation_id,interaction_id,context_hash,context_json,built_at) VALUES (:t,:id,1,:e,:wi,1,:wh,:p,:a,:workspace,:conversation,:i,:h,CAST(:body AS JSONB),:now)"),dict(t=env.tenant,id=context['context_id'],e=execution,wi=intent['work_intent_id'],wh=intent['intent_hash'],p=env.subject,a=agent,workspace=str(uuid4()),conversation=str(uuid4()),i=interaction,h=context['context_hash'],body=canonical_json(context),now=stamp))
    snapshot=admission.snapshot(snapshot_id=str(uuid4()),version=int(datetime.now(UTC).timestamp()*1000)%9000+1,created_at=stamp)
    # Multiple executions in one test tenant get a monotonic tenant version.
    with sessions()as s:version=s.execute(text('SELECT COALESCE(max(snapshot_version),0)+1 FROM ae_capability_snapshot WHERE tenant_id=:t'),dict(t=env.tenant)).scalar_one()
    snapshot=admission.snapshot(snapshot_id=snapshot['capability_snapshot_id'],version=version,created_at=stamp)
    SqlAlchemyCapabilitySnapshotRepository(sessions,binding_validator=admission.validate_binding).save(snapshot)
    plan=admission.plan(work_intent=intent,agent_context=context,capability_snapshot=snapshot)
    SqlAlchemyAgentPlanRepository(sessions).save(tenant_id=env.tenant,agent_plan=plan,created_at=stamp)
    validation=admission.validate(agent_plan=plan,work_intent=intent,agent_context=context,capability_snapshot=snapshot,validated_at=stamp)
    assert validation['status']=='VALID',validation
    SqlAlchemyPlanValidationRepository(sessions).save_and_apply_runtime(tenant_id=env.tenant,result=validation,expected_execution_version=1)
    compiled=admission.compile(agent_plan=plan,validation_result=validation,agent_context=context,capability_snapshot=snapshot,compiled_at=stamp)
    repository=SqlAlchemyExecutablePlanRepository(sessions,binding_validator=admission.validate_binding)
    assert repository.save(tenant_id=env.tenant,executable_plan=admission.validate_compiled(compiled))==compiled
    assert repository.get(tenant_id=env.tenant,executable_plan_id=compiled['executable_plan_id'])==compiled
    return dict(admission=admission,intent=intent,context=context,snapshot=snapshot,plan=plan,validation=validation,compiled=compiled)
