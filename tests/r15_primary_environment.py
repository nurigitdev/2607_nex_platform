"""Real PostgreSQL/OA/WC/EOS protected-test assembly and explicitly scoped cleanup."""
from contextlib import contextmanager
from datetime import UTC,datetime,timedelta
from pathlib import Path
from types import SimpleNamespace
import asyncio,json,os,sys
from uuid import uuid4
from sqlalchemy import create_engine,text
from sqlalchemy.orm import sessionmaker
from nex_oa.memberships import SqlAlchemyOaTenantMembershipRegistry
from nex_oa.authorization_repository import SqlAlchemyOaAuthorizationRepository
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.authorization_service import OaAuthorizationService
from nex_wc.approvals import SqlAlchemyApprovalWorkItemRepository,ApprovalWorkItemService,ApprovalDecisionService,ApprovalDecisionAuthorizer
from nex_ae_api.nsl_native_state import NativeControlledStateStore
from nex_ae_api.nsl_native_primary_schema import install_native_primary_schema,SCHEMA_SHA256
from nex_ae_api.nsl_approval_requests import SqlAlchemyProtectedApprovalRequestStore
from nex_ae_api.nsl_idempotency import SqlAlchemyNslIdempotencyEvidencePort
from nex_ae_api.nsl_write_evidence import SqlAlchemyNslWriteEvidencePort
from nex_ae_api.nsl_runtime_policy import PlatformRuntimePolicyAdapter
from nex_nsl_protected_write_ports import NativeProtectedPorts,validate_checkpoint,validate_outcome
from nex_nsl_protected_write_host import execute_protected_write,digest
from nex_nsl_read_transport import canonical
from nex_nsl_write_observation import wire
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from nsl.core import STRING,ValueEnvelope,CommitState
from nsl.validation import BusinessPreconditionMechanism
from nsl.tools import ToolResultEnvelope,tool_result_hash
from r14_protected_write_support import ROOT,BINARY,case
from r14_write_shadow_support import public_api

SCOPES=['nsl:skill:execute','nsl:prepare:command','approval:decide','finance:voucher:write','finance:voucher-draft:create','project:application:create','project:application:submit','project:application:request-approval','project:application:read','project:project:create','project:project:read','project:project:admin','project:membership:manage']

class CurrentOa:
    def __init__(self,sessions):
        repo=SqlAlchemyOaAuthorizationRepository(sessions);self.repository=repo;self.registry=SqlAlchemyOaTenantMembershipRegistry(sessions);self.service=OaAuthorizationService(repo,OaEffectiveAuthorizationResolver(repo),self.registry)
    def effective_authorization(self,**kw):
        result=self.service.effective_authorization(**kw)['authorization'];return result|dict(active=True)

class PolicySource:
    def __init__(self,oa,scope,contract):self.oa=oa;self.scope=scope;self.contract=contract
    def resolve(self,q):
        auth=self.oa.effective_authorization(tenant_id=q.tenant_id,subject_id=q.subject_id);now=datetime.now(UTC)
        allowed=self.scope in auth['scopes']and q.tool_id==self.contract.tool_id
        d=dict(tenant_id=q.tenant_id,agent_execution_id=q.business_operation_id,executable_step_id=q.write_node_id,business_operation_id=q.business_operation_id,actor_ref=q.subject_id,agent_ref='protected-native-test',org_scope_refs=[],project_ref='protected-project-scope',resource_refs=[q.tool_id],capability='WRITE',operation_class=self.contract.operation_kind.value,data_classification='INTERNAL',typed_parameters={},business_object_type='PROTECTED_TEST_OPERATION')
        d['operation_fingerprint']=semantic_sha256_hash_ref(d);h=semantic_sha256_hash_ref(dict(descriptor=d,authorization=auth))
        return dict(tenant_id=q.tenant_id,business_operation_id=q.business_operation_id,oa_decision_ref='oa-revision:'+auth['revision_hash'],oa_allowed=allowed,protected_operation=d,operation_trust_decision=dict(decision='ALLOW'if allowed else'DENY',decision_mode='RULE_EVALUATED',assurance_level='HIGH',operation_fingerprint=d['operation_fingerprint'],rule_set_ref='policy:protected-native-test',rule_set_version='1',facts_hash=semantic_sha256_hash_ref(auth),proof_ref='oa:'+auth['revision_hash'],reason_code=None,decision_hash=h,evaluated_at=now.isoformat(),expires_at=(now+timedelta(minutes=2)).isoformat()),required_assurance_level='HIGH')

def _environment():
    import psycopg
    from psycopg import sql
    from sqlalchemy.engine import make_url
    from nex_runtime import psycopg_database_url
    from run_migrations import run_service_migrations
    config=Path(os.environ.get('NEX_R15_S01_DATABASE_CONFIG',ROOT/'reports/r15-s01/postgres/private/environment.json'))
    base=json.loads(config.read_bytes());schema='r15_s01_'+uuid4().hex;urls={};engines={};sessions={};resources=[];created=[]
    tenant='R'+uuid4().hex[:3].upper();subject='native-requester';approver='native-approver'
    try:
        for key,url in base.items():
            name=key.split('_')[1].lower()
            with psycopg.connect(psycopg_database_url(url),autocommit=True)as connection:
                assert tuple(connection.execute('SELECT current_database(),current_user').fetchone())==(f'nex_{name}_test',f'nex_{name}_user')
                connection.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
            created.append(key)
            effective=make_url(url).update_query_dict({'options':'-csearch_path='+schema+',public'}).render_as_string(hide_password=False);urls[key]=effective
            service='nex-ae-api'if name=='ae'else'nex-'+name
            run_service_migrations(service,database_url=effective,profile='test')
            engines[name]=create_engine(effective);sessions[name]=sessionmaker(bind=engines[name],expire_on_commit=False)
            if name=='ae':
                receipt=install_native_primary_schema(engines[name],mode='DEV_TEST_RUST_PRIMARY',expected_sha256=SCHEMA_SHA256)
                assert receipt['ordinary_migration_head']=='2517_ae_product_preparation_resume' and receipt['installed']
                assert not install_native_primary_schema(engines[name],mode='DEV_TEST_RUST_PRIMARY',expected_sha256=SCHEMA_SHA256)['installed']
        oa=CurrentOa(sessions['oa'])
        for name in [subject,approver,'member-a','member-b','TEAM_LEAD','CEO']:
            oa.registry.ensure_membership(dict(tenant_id=tenant,tenant_display_name=tenant,subject_id=name,subject_display_name=name,roles=[name if name in ('TEAM_LEAD','CEO')else 'employee'],scopes=SCOPES))
        for role in ['employee','TEAM_LEAD','CEO']:
            oa.repository.upsert_role(dict(tenant_id=tenant,role_id=role,display_name=role,status='ACTIVE',scopes=['approval:decide'],metadata={}),context=dict(actor_ref='nex.service:protected-test',request_id='seed-'+uuid4().hex,trace_id=uuid4().hex))
        # Explicit R15-only OA grant, requested by the user; never a role default.
        member=oa.registry.get_membership(tenant_id=tenant,subject_id=subject)
        oa.registry.replace_authority(tenant_id=tenant,subject_id=subject,payload=dict(expected_revision=member['membership']['revision'],roles=['employee'],scopes=SCOPES+['nsl:replay:read']))
        assert 'nsl:replay:read' in oa.effective_authorization(tenant_id=tenant,subject_id=subject)['scopes']
        assert 'nsl:replay:read' not in oa.effective_authorization(tenant_id=tenant,subject_id=approver)['scopes']
        def assert_environment():
            for name,engine in engines.items():
                with engine.connect()as c:
                    assert tuple(c.execute(text('SELECT current_database(),current_user,current_schema()')).one())==(f'nex_{name}_test',f'nex_{name}_user',schema)
        assert_environment()
        yield SimpleNamespace(engines=engines,sessions=sessions,urls=urls,schema=schema,resources=resources,tenant=tenant,subject=subject,approver=approver,oa=oa,assert_environment=assert_environment)
    finally:
        # Reuse the existing protected PostgreSQL lifecycle-test boundary:
        # remove only the uniquely created disposable schema; immutable revision
        # and decision DELETE guards remain installed and are never disabled.
        for engine in resources:engine.dispose()
        for engine in engines.values():engine.dispose()
        residue={}
        for key in created:
            with psycopg.connect(psycopg_database_url(base[key]),autocommit=True)as connection:
                connection.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))
                assert connection.execute('SELECT to_regnamespace(%s)',(schema,)).fetchone()[0]is None
                residue[key]=dict(disposable_schema_removed=True,remaining_schema_count=0)
        report=ROOT/'reports/r15-s01/postgres';report.mkdir(parents=True,exist_ok=True);(report/('cleanup-'+schema+'.json')).write_text(json.dumps(dict(tenant=tenant,schema=schema,residue=residue),sort_keys=True)+'\n')



class environment:
    """Class scope keeps frozen boundary errors intact during fixture cleanup."""
    def __enter__(self):
        self.iterator=_environment()
        return next(self.iterator)
    def __exit__(self,*_):
        self.iterator.close()
        return False
