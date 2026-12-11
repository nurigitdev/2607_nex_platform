"""Protected test assembly; no Python Controlled WRITE coordinator is used."""
from datetime import UTC,datetime,timedelta
from pathlib import Path
from uuid import uuid4
import hashlib,json,os,asyncio
from types import SimpleNamespace
from nsl.ir import NsoCodec
from nex_nsl_primary_compile import compile_native,DEFAULT_LIMITS
from nex_nsl_primary_host import digest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from nsl.adapters.ed25519 import Ed25519PackageSigner
from nsl.compiler import NslCompiler
from nsl.cli_config import load_tool_catalog_document
from nsl.nsp import NspBuilder
from nsl.preflight import ExecutionTrustProfile
from nsl.core import STRING,ValueEnvelope
from nsl.tools import MockToolExecutor
from nsl.cli_runtime import build_execution_request
from nex_ae_api.nsl_read_backends import build_v01_skill_execution_job
from nex_nsl_write_observation import wire
from r14_read_shadow_support import fixture as seed_fixture,rehash

ROOT=Path(__file__).resolve().parents[1]
BINARY=Path(os.environ.get('NEX_R15_PRIMARY_HOST',ROOT/('native/nsl-dev-test-primary-host/target/debug/nex-nsl-dev-test-primary-host'+('.exe'if os.name=='nt'else''))))

def shape(v,name='Payload'):
    if type(v)is bool:return dict(kind='primitive',name='Bool')
    if type(v)is int:return dict(kind='primitive',name='Int')
    if isinstance(v,str):return dict(kind='primitive',name='String')
    if isinstance(v,list):return dict(kind='list',item=shape(v[0],name+'Item')if v else dict(kind='primitive',name='String'))
    if isinstance(v,dict):return dict(kind='record',name=name,fields=[dict(name=k,type=shape(x,name+k.title()))for k,x in sorted(v.items())])
    raise ValueError('Use explicit typed inputs, not untyped null/float')

def case(*,payload,tool_id,scope,tenant,subject,authorization,operation='CREATE',verify=True,execution=None,business=None,result_type=None,read_only=False,language="0.2"):
    seed=seed_fixture();now=datetime.now(UTC);prefix='PLATFORM.PREPARE_COMMAND';schema=shape(payload)
    read=dict(tool_id=prefix,version='1.0.0',capability='READ',inputs=[dict(name='seed',type=dict(kind='primitive',name='Int'))],output=schema,required_scope='nsl:prepare:command',output_classification='INTERNAL',risk='READ_ONLY',timeout_ms=5000)
    semantics=dict(side_effect=True,atomicity='ATOMIC',approval=dict(required=True),preconditions=dict(supported=True),idempotency=dict(required=True,scope='TOOL_AND_TENANT',retention='PROVIDER_DEFINED',duplicate_behavior='RETURN_ORIGINAL_RESULT',payload_conflict_behavior='IDEMPOTENCY_CONFLICT'),commit=dict(confirmation='EXPLICIT'))
    if verify:semantics['verification']=dict(tool_id='PLATFORM.VERIFY_RESULT',reference_schema=dict(kind='primitive',name='String'),consistency_hint='READ_AFTER_WRITE_STRONG')
    result_type=result_type or dict(kind='primitive',name='String')
    result_expression='result.'+result_type['fields'][0]['name']if result_type.get('kind')=='record'else'result'
    write=dict(tool_id=tool_id,version='1.0.0',capability='WRITE',inputs=schema['fields'],output=result_type,required_scope=scope,output_classification='INTERNAL',risk='WRITE',operation_kind=operation,risk_level='R3',timeout_ms=5000,write_semantics=semantics)
    verifier=dict(tool_id='PLATFORM.VERIFY_RESULT',version='1.0.0',capability='READ',inputs=[dict(name='reference',type=dict(kind='primitive',name='String'))],output=dict(kind='primitive',name='String'),required_scope=scope,output_classification='INTERNAL',risk='READ_ONLY',timeout_ms=5000)
    document=dict(tools=[read,write,verifier]);catalog=load_tool_catalog_document(document)
    arguments=','.join(k+'=command.'+k for k in sorted(payload))
    source=f'''language NSL "0.2";skill PROTECTED.WRITE {{version "1.0.0";risk WRITE;
requires {{tool {prefix} version "1.0.0";tool {tool_id} version "1.0.0";}}
limits {{tool_calls 8;loop_iterations 2;emitted_rows 2;collection_size 100;}}
input {{n:Int classification INTERNAL;}} output {{reference:String classification INTERNAL;}}
let command=read {prefix}(seed:n);
check READY {{assert n == 1;severity ERROR;on_fail STOP;message "Protected input check";}}
approve APPLY {{message "Apply protected operation?";}}
let result=write {tool_id}({arguments}) approved_by APPLY;emit {{reference:{result_expression};}}}}'''
    if read_only:
        selected=next(k for k,v in sorted(payload.items())if isinstance(v,str))
        source=f'''language NSL "{language}"; skill PROTECTED.READ {{version "1.0.0";risk {"READ_VALIDATE"if language=="0.1"else"READ_ONLY"};
requires {{tool {prefix} version "1.0.0";}} limits {{tool_calls 8;loop_iterations 2;emitted_rows 2;collection_size 100;}}
input {{n:Int classification INTERNAL;}} output {{reference:String classification INTERNAL;}}
let command=read {prefix}(seed:n);emit {{reference:command.{selected};}}}}'''
    native=asyncio.run(compile_native(environment='test',source_id='memory:root',logical_path='memory/root.ns',source=source,includes={},catalog=document,limits=DEFAULT_LIMITS,executable=BINARY,expected_binary_sha256=digest(BINARY.read_bytes())))
    assert native['compiled'],native
    nso=bytes.fromhex(native['nso_hex']);skill=NsoCodec.decode(nso)
    # Python is an observational compile comparator only. Signed package input
    # comes exclusively from native bytes, and Runtime decodes that package.
    shadow=NslCompiler(catalog).compile(source)
    assert (nso,native['semantic_hash'],native['source_bundle_hash'])==(shadow.nso_bytes,shadow.semantic_hash,shadow.source_bundle_hash)
    compiled=SimpleNamespace(nso_bytes=nso,skill=skill,semantic_hash=native['semantic_hash'],source_bundle_hash=native['source_bundle_hash'])
    key=Ed25519PrivateKey.generate();signer=Ed25519PackageSigner('protected-test-key',key.private_bytes_raw());package=NspBuilder().build([compiled.nso_bytes],signer)
    artifact=seed['artifact'];artifact.update(skill_id=compiled.skill.skill_id,skill_version=compiled.skill.skill_version,skill_semantic_hash=compiled.semantic_hash,package_hash=package.package_hash,package_id='nsp:'+package.package_hash.removeprefix('sha256:'),signing_key_id=signer.key_id,backend_artifact_handle='nsp+sha256://'+package.package_hash.removeprefix('sha256:')+'/'+compiled.skill.skill_id+'@'+compiled.skill.skill_version)
    artifact['trust_evidence'].update(verified_at=now.isoformat().replace('+00:00','Z'));rehash(artifact['trust_evidence'],'evidence_hash');rehash(artifact,'artifact_hash')
    context=seed['context_projection'];context['verified_principal'].update(tenant_id=tenant,subject_id=subject,roles=list(authorization['roles']),scopes=list(authorization['scopes']),auth_context_ref='oa-revision:'+authorization.get('revision_hash','test'));rehash(context,'projection_hash')
    req=seed['request'];req.update(tenant_id=tenant,skill_id=compiled.skill.skill_id,expected_semantic_hash=compiled.semantic_hash,context_projection_hash=context['projection_hash'])
    job=build_v01_skill_execution_job(request=req,context_projection=context,artifact=artifact)
    job['execution_id']=execution or 'native-'+uuid4().hex
    trust=ExecutionTrustProfile.production(tenant_id=tenant,trust_policy_id=artifact['trust_evidence']['trust_policy_id'],expected_package_id='nsp:'+package.package_hash,expected_artifact_hash='sha256:'+hashlib.sha256(compiled.nso_bytes).hexdigest(),expected_semantic_hash=compiled.semantic_hash,trusted_publisher_ids=frozenset([artifact['publisher_id']]),trusted_signing_key_ids=frozenset([signer.key_id]),max_trust_age_seconds=600)
    frame=dict(format='NEX-NSL-DEV-TEST-PRIMARY-INPUT',schema_version='1.0',job=job,business_operation_id=business or str(uuid4()),artifact=artifact,package_hex=package.data.hex(),catalog=document,verification_keys={signer.key_id:key.public_key().public_bytes_raw().hex()},trust_profile=wire(trust),action='SUSPEND',now=now.isoformat())
    return dict(language=language,operation_semantics='READ'if read_only else'WRITE',frame=frame,context_projection=context,request=req,compiled=compiled,catalog=catalog,contract=catalog.resolve(tool_id,'1.0.0'),payload=payload,source=source)
