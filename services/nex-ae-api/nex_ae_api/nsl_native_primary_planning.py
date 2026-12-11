"""Host-owned dev/test planning admission. Nothing here selects production routing.

The nested binding has a distinct version. Shared plan/capability algorithms
receive this instance's validator explicitly; default validators reject it.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from copy import deepcopy
from hashlib import sha256
import json
import re
from uuid import uuid4

from nex_runtime.semantic_hashes import canonical_json, semantic_sha256_hash_ref, validate_hash_ref
from nex_nsl_primary_host import NativePrimaryError
from .agent_plans import validate_agent_plan_contract
from .executable_plans import compile_executable_plan, validate_executable_plan_contract
from .plan_validation import validate_agent_plan
from .planning_capabilities import build_capability_snapshot, validate_capability_contract, validate_capability_snapshot_contract
from .nsl_native_primary_store import PROFILE

BINDING_VERSION = 'nex.dev-test.native-skill-binding/1.0'
ADMISSION_VERSION = 'nex.dev-test.native-planning-admission/1.0'
COMPILER_VERSION = 'nex.dev-test.native/1.0'
RESULT_CONTRACT = 'contract://nex/ae/native-primary-result/v1'
_FIELDS = frozenset(('schema_version','environment','tenant_id','subject_id','capability_id','skill_id','skill_version','semantic_hash','package_hash','host_admission_sha256','producer_commit','language_version','ir_version','operation_semantics','input_contract_ref','trust_policy_id'))


def _fail(field):
    raise NativePrimaryError('$.planning.' + field)


class NativePlanningAdmission:
    """A trusted composition object, not a Job field or a request option.

    `expected_sha256` is an independent deployment pin. The callback verifies
    current principal/authority before each planning or validation operation.
    The admitted descriptor is copied to immutable canonical bytes.
    """
    def __init__(self, *, environment, descriptor, expected_sha256, authorize: Callable[[], None]):
        if environment not in ('local_mock','test'):
            _fail('environment')
        if not callable(authorize) or not isinstance(descriptor, Mapping) or set(descriptor) != _FIELDS:
            _fail('admission')
        d = deepcopy(dict(descriptor))
        if d['schema_version'] != ADMISSION_VERSION or d['environment'] != environment:
            _fail('admission.version')
        if any(not isinstance(v,str) or not v or len(v)>256 or any(ord(c)<32 for c in v) for v in d.values()):
            _fail('admission.fields')
        for key in ('skill_id','capability_id'):
            if re.fullmatch(r'[A-Z][A-Z0-9_]*(\.[A-Z][A-Z0-9_]*)+',d[key]) is None:
                _fail('admission.'+key)
        if re.fullmatch(r'[\x21-\x7e]{1,64}',d['skill_version']) is None:
            _fail('admission.skill_version')
        for key in ('semantic_hash','package_hash'):
            try: validate_hash_ref(d[key])
            except ValueError: _fail('admission.'+key)
        if re.fullmatch(r'[0-9a-f]{64}',d['host_admission_sha256']) is None or re.fullmatch(r'[0-9a-f]{40}',d['producer_commit']) is None:
            _fail('admission.producer')
        if (d['language_version'],d['ir_version']) not in (('0.1','1.0'),('0.2','1.1')) or d['operation_semantics'] not in ('READ','WRITE'):
            _fail('admission.runtime')
        if environment=='local_mock' and d['operation_semantics']!='READ':
            _fail('admission.write_environment')
        if not d['input_contract_ref'].startswith('contract://'):
            _fail('admission.input_contract')
        from nex_nsl_primary_validation import bounded
        bounded(d)
        raw = canonical_json(d).encode()
        if sha256(raw).hexdigest()!=expected_sha256:
            _fail('admission.hash')
        self._raw=raw; self._authorize=authorize; self.sha256=expected_sha256

    @property
    def descriptor(self):
        return json.loads(self._raw)

    def binding(self):
        self._authorize(); d=self.descriptor
        return dict(schema_version=BINDING_VERSION, skill_id=d['skill_id'], capability_id=d['capability_id'], exact_skill_version=d['skill_version'], skill_semantic_hash=d['semantic_hash'], runtime_contract_ref='contract://nex/ae/native-primary-runtime/v1', trust_policy_id=d['trust_policy_id'], backend_profile=PROFILE, package_requirement='SIGNED_TRUSTED_ACTIVE', package_hash=d['package_hash'], planning_admission_sha256=self.sha256, host_admission_sha256=d['host_admission_sha256'], producer_commit=d['producer_commit'], tenant_id=d['tenant_id'], subject_id=d['subject_id'], language_version=d['language_version'], ir_version=d['ir_version'], operation_semantics=d['operation_semantics'])

    def validate_binding(self, value, *, operation_semantics=None):
        expected=self.binding()
        if not isinstance(value,Mapping) or dict(value)!=expected:
            _fail('binding')
        if operation_semantics is not None and operation_semantics!=expected['operation_semantics']:
            _fail('binding.operation_semantics')
        return expected

    def capability(self):
        d=self.descriptor
        return validate_capability_contract(dict(capability_id=d['capability_id'], capability_version=d['skill_version'], status='ACTIVE', allowed_logical_step_types=['LOCAL_CAPABILITY'], executable_step_type='LOCAL_SKILL', executor_kind='LOCAL_SKILL', input_contract_ref=d['input_contract_ref'], output_contract_ref=RESULT_CONTRACT, operation_semantics=d['operation_semantics'], local_skill_binding=self.binding()),binding_validator=self.validate_binding)

    def snapshot(self, *, snapshot_id, version, created_at):
        return build_capability_snapshot(tenant_id=self.descriptor['tenant_id'],capability_snapshot_id=snapshot_id,snapshot_version=version,created_at=created_at,capabilities=[self.capability()],binding_validator=self.validate_binding)

    def validate_snapshot(self, value):
        normalized=validate_capability_snapshot_contract(value,binding_validator=self.validate_binding)
        if normalized['tenant_id']!=self.descriptor['tenant_id'] or normalized['capabilities']!=[self.capability()]:
            _fail('snapshot')
        return normalized

    def plan(self, *, work_intent, agent_context, capability_snapshot, agent_plan_id=None):
        """Deterministic exact-capability planning; never seed a compiled Step row."""
        self._authorize(); d=self.descriptor; snap=self.validate_snapshot(capability_snapshot)
        identity=agent_context.get('identity',{})
        if identity.get('tenant_id')!=d['tenant_id'] or identity.get('subject_id',identity.get('principal_id'))!=d['subject_id']:
            _fail('principal')
        if work_intent.get('execution_id')!=agent_context.get('execution_id'):
            _fail('execution_id')
        def ref(record, id_key,version_key,hash_key):
            return dict(id=record[id_key],version=record[version_key],hash=record[hash_key])
        plan=dict(schema_version='1.1',agent_plan_id=agent_plan_id or str(uuid4()),agent_plan_version=1,execution_id=work_intent['execution_id'],work_intent_ref=ref(work_intent,'work_intent_id','intent_revision','intent_hash'),agent_context_ref=ref(agent_context,'context_id','context_generation','context_hash'),capability_snapshot_ref=ref(snap,'capability_snapshot_id','snapshot_version','snapshot_hash'),plan_kind='DIRECT',goal=work_intent['goal'],completion_criteria=[dict(criterion_id=c['criterion_id'],description=c['description'],required=c['required'],required_terminal_step_refs=['S1']) for c in work_intent['completion_criteria']],planning_constraints=dict(max_plan_steps=12,max_delegation_depth=0,max_parallel_steps=1),steps=[dict(step_id='S1',step_type='LOCAL_CAPABILITY',title='Execute admitted native Skill',objective='Execute the exact development/test native Skill.',depends_on=[],required_capability=d['capability_id'],capability_version_constraint=d['skill_version'],input_bindings=[],output_contract_ref=RESULT_CONTRACT,completion_criteria=['The native result is durably recorded.'],aggregation=None,report=None)],planner_provenance=dict(builder_type='DIRECT_BINDER',route_decision_ref='plan-profile://ae/dev-test-native/v1',template_ref=None,input_context_hash=agent_context['context_hash'],prompt_binding_key=None,prompt_template_version_id=None,prompt_content_sha256=None,rendered_prompt_hash=None,model_profile=None,model_ref=None))
        plan['plan_hash']=semantic_sha256_hash_ref(plan)
        return validate_agent_plan_contract(plan)

    def validate(self, *, agent_plan, work_intent, agent_context, capability_snapshot, **kwargs):
        self.plan(work_intent=work_intent,agent_context=agent_context,capability_snapshot=capability_snapshot,agent_plan_id=agent_plan['agent_plan_id'])
        # The ordinary validator still checks exact lineage, graph and semantics.
        return validate_agent_plan(agent_plan=agent_plan,work_intent=work_intent,agent_context=agent_context,capability_snapshot=capability_snapshot,binding_validator=self.validate_binding,**kwargs)

    def compile(self, *, agent_plan, validation_result, agent_context, capability_snapshot, **kwargs):
        self._authorize(); self.validate_snapshot(capability_snapshot)
        identity=agent_context.get('identity',{})
        d=self.descriptor
        if identity.get('tenant_id')!=d['tenant_id'] or identity.get('subject_id',identity.get('principal_id'))!=d['subject_id']:
            _fail('principal')
        return self.validate_compiled(compile_executable_plan(agent_plan=agent_plan,validation_result=validation_result,agent_context=agent_context,capability_snapshot=capability_snapshot,binding_validator=self.validate_binding,compiler_version=COMPILER_VERSION,**kwargs))

    def validate_compiled(self, value):
        self._authorize()
        result=validate_executable_plan_contract(value,binding_validator=self.validate_binding)
        if result['compiler_version']!=COMPILER_VERSION or len(result['steps'])!=1 or result['steps'][0]['skill_binding']!=self.binding():
            _fail('compiled')
        return result
