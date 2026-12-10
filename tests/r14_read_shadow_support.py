"""Fresh signed fixture artifacts and real Platform PlanStep projections."""
from copy import deepcopy
import json
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from nsl.adapters.ed25519 import Ed25519PackageSigner
from nsl.cli_config import load_tool_catalog_document
from nsl.compiler import NslCompiler
from nsl.nsp import NspBuilder
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

ROOT = Path(__file__).resolve().parents[1]


def rehash(data, field):
    data.pop(field, None)
    data[field] = semantic_sha256_hash_ref(data)
    return data


def fixture(language="0.2", *, missing_scope=None, check_fail=False):
    primitive = dict(kind="primitive", name="Int")
    tool = dict(tool_id="TEST.READ", version="1.0.0", capability="READ", inputs=[dict(name="x", type=primitive)],
        output=primitive, required_scope="read", output_classification="INTERNAL", risk="READ_ONLY", timeout_ms=1000)
    catalog_document = dict(tools=[tool])
    source = f'''language NSL "{language}";
skill TEST.READ_SHADOW {{
 version "1.0.0"; risk {"READ_VALIDATE" if language=="0.1" else "READ_ONLY"};
 requires {{tool TEST.READ version "1.0.0";}}
 limits {{tool_calls 3; loop_iterations 2; emitted_rows 2; collection_size 10;}}
 input {{n:Int classification INTERNAL;}}
 output {{value:Int classification INTERNAL;}}
 let v = read TEST.READ(x:n);
 {"check value_check { assert v > 100; severity ERROR; on_fail STOP; message \"Value must exceed boundary\"; }" if check_fail else ""}
 emit {{value:v;}}
}}'''
    compiled = NslCompiler(load_tool_catalog_document(catalog_document)).compile(source)
    private = Ed25519PrivateKey.generate()
    signer = Ed25519PackageSigner("r14-read-fixture", private.private_bytes_raw())
    package = NspBuilder().build([compiled.nso_bytes], signer)
    examples = ROOT / "docs/transition/P6/contracts/examples"
    context = json.loads((examples / "p6-golden-context-projection-v1.json").read_bytes())
    context["verified_principal"].update(tenant_id="tenant-a", subject_id="reader-a", roles=["reader"], scopes=["nsl:skill:execute", "read"])
    if missing_scope is not None: context["verified_principal"]["scopes"].remove(missing_scope)
    context["runtime_context_entries"] = []
    rehash(context, "projection_hash")
    artifact = json.loads((examples / "p6-golden-verified-artifact-v1.json").read_bytes())
    artifact.update(skill_id=compiled.skill.skill_id, skill_version=compiled.skill.skill_version,
        skill_semantic_hash=compiled.semantic_hash, package_hash=package.package_hash,
        package_id="nsp:" + package.package_hash.removeprefix("sha256:"), signing_key_id=signer.key_id,
        backend_artifact_handle="nsp+sha256://" + package.package_hash.removeprefix("sha256:") + "/TEST.READ_SHADOW@1.0.0")
    rehash(artifact, "artifact_hash")
    request = json.loads((examples / "p6-golden-skill-execution-request-v1.json").read_bytes())
    request.update(tenant_id="tenant-a", skill_id=compiled.skill.skill_id, exact_skill_version=compiled.skill.skill_version,
        expected_semantic_hash=compiled.semantic_hash, compiled_inputs=dict(n=1), input_provenance=dict(n="USER"),
        context_projection_hash=context["projection_hash"])
    return dict(request=request, context_projection=context, artifact=artifact, package=package.data,
        catalog_document=catalog_document, verification_keys={signer.key_id:private.public_key().public_bytes_raw()})


def work_code_fixture(tenant, subject, project):
    case = fixture()
    string = dict(kind="primitive", name="String")
    fields = [dict(name=k, type=dict(kind="primitive", name="Int" if k=="revision" else "String")) for k in ("project_id", "revision", "state", "work_set_hash")]
    tool = dict(tool_id="PROJECT.WORK_CODE_SET.GET", version="1.0.0", capability="READ",
        inputs=[dict(name=k,type=string) for k in ("tenant_id","requester_subject_id","project_id","effective_on")],
        output=dict(kind="record",name="WorkCodeSet",fields=fields), required_scope="project:work-code:read",
        output_classification="INTERNAL", risk="READ_ONLY", timeout_ms=15_000)
    catalog = dict(tools=[tool])
    source = '''language NSL "0.2";
skill PROJECT.WORK_CODE_SET.READ_SHADOW {
 version "1.0.0"; risk READ_ONLY;
 requires {tool PROJECT.WORK_CODE_SET.GET version "1.0.0";}
 limits {tool_calls 1; loop_iterations 1; emitted_rows 1; collection_size 1;}
 input {tenant_id:String classification INTERNAL;requester_subject_id:String classification INTERNAL;project_id:String classification INTERNAL;effective_on:String classification INTERNAL;}
 output {project_id:String classification INTERNAL;revision:Int classification INTERNAL;state:String classification INTERNAL;work_set_hash:String classification INTERNAL;}
 let result = read PROJECT.WORK_CODE_SET.GET(tenant_id:tenant_id,requester_subject_id:requester_subject_id,project_id:project_id,effective_on:effective_on);
 emit {project_id:result.project_id;revision:result.revision;state:result.state;work_set_hash:result.work_set_hash;}
}'''
    compiled = NslCompiler(load_tool_catalog_document(catalog)).compile(source)
    key = Ed25519PrivateKey.generate()
    signer = Ed25519PackageSigner("r14-work-code", key.private_bytes_raw())
    package = NspBuilder().build([compiled.nso_bytes], signer)
    case.update(package=package.data, catalog_document=catalog,verification_keys={signer.key_id:key.public_key().public_bytes_raw()})
    context, request, artifact = (case[k] for k in ("context_projection","request","artifact"))
    context["verified_principal"].update(tenant_id=tenant,subject_id=subject,scopes=["nsl:skill:execute","project:work-code:read"])
    rehash(context,"projection_hash")
    artifact.update(skill_id=compiled.skill.skill_id, skill_semantic_hash=compiled.semantic_hash,
        package_hash=package.package_hash,package_id="nsp:"+package.package_hash.removeprefix("sha256:"),signing_key_id=signer.key_id,
        backend_artifact_handle="nsp+sha256://"+package.package_hash.removeprefix("sha256:")+"/PROJECT.WORK_CODE_SET.READ_SHADOW@1.0.0")
    rehash(artifact,"artifact_hash")
    values=dict(tenant_id=tenant,requester_subject_id=subject,project_id=project,effective_on="2026-01-01")
    request.update(tenant_id=tenant,skill_id=compiled.skill.skill_id,expected_semantic_hash=compiled.semantic_hash,
        compiled_inputs=values,input_provenance={k:"CONTEXT" for k in values},context_projection_hash=context["projection_hash"])
    return case
