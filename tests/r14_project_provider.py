"""Current EOS application and governed membership APIs backed by real PostgreSQL."""
import asyncio,json,hashlib
from datetime import UTC,datetime,timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import httpx
from sqlalchemy import text
from nex_eos import (create_eos_app,NvtProjectInput,SqlAlchemyEosProjectRepository,SqlAlchemyEosProjectApplicationRepository,EosProjectApplicationService,EosProjectApplicationApprovalService,SqlAlchemyEosApprovalPolicyRepository,ApprovalPolicyInput,ApprovalPolicyStageInput,EosGovernedProjectService,SqlAlchemyEosBusinessTransactionCoordinator)
from nex_eos.project_authorization import EosProjectAuthorizationGate,SqlAlchemyEosProjectAuthorizationContextSource
from nex_eos.outbox_publication import SqlAlchemyEosOutboxPublisher,EosOutboxPublishReceipt
from nex_oa.project_entitlements import OaProjectAuthorizationDecisionService,SqlAlchemyOaProjectGrantRepository
from nex_oa.project_entitlement_sync import SqlAlchemyOaProjectEntitlementInbox
from nex_wc.approvals import SqlAlchemyApprovalWorkItemRepository,ApprovalWorkItemService,ApprovalDecisionService,ApprovalDecisionAuthorizer
from nex_wc.approval_event_delivery import SqlAlchemyApprovalEventDeliveryStore
from nex_runtime import issue_mock_service_token
from nex_runtime.semantic_hashes import nsl_write_payload_hash_ref
from nsl.core import STRING,ValueEnvelope,DataClassification
from nsl.write_execution import WriteCommitted,WriteResultEnvelope,WriteOutcomeIdentity,WriteNotCommitted
from nex_nsl_read_transport import canonical
from r14_protected_write_support import ROOT

class ProjectProvider:
    def __init__(self,env):
        self.env=env;self.calls=[];self.last={};self.app_id=str(uuid4());self.nvt=str(uuid4());self.policy_id=str(uuid4());self.project=None
        urls=env.urls
        self.app=create_eos_app(environ=dict(NEX_EOS_SERVICE_ID='nex-eos',NEX_PROFILE='test',NEX_VERSION='2.1-r14-s04',NEX_BUILD_SHA='protected-native',NEX_EOS_DATABASE_URL=urls['NEX_EOS_TEST_DATABASE_URL'],NEX_SERVICE_TOKEN_ROLLOUT_PROFILE='TEST_MOCK'))
        env.resources.append(self.app.state.eos_database_runtime.engine)
        self.projects=SqlAlchemyEosProjectRepository(env.sessions['eos']);self.projects.create_nvt_project(NvtProjectInput(env.tenant,self.nvt,'NVT-'+env.tenant,'Protected Portfolio'))
        self.applications=SqlAlchemyEosProjectApplicationRepository(env.sessions['eos']);self.wc=SqlAlchemyApprovalWorkItemRepository(env.sessions['wc']);self.wc_service=ApprovalWorkItemService(self.wc)
        SqlAlchemyEosApprovalPolicyRepository(env.sessions['eos']).create_policy(ApprovalPolicyInput(tenant_id=env.tenant,approval_policy_id=self.policy_id,policy_key='r14-s04.project.committee',name='Protected committee',approval_domain='BUSINESS_FORMAL',effective_from=datetime.now(UTC)-timedelta(days=1),transaction_type='PROJECT_APPLICATION',stages=(ApprovalPolicyStageInput('TEAM_LEAD'),ApprovalPolicyStageInput('CEO'))))
        self.approvals=EosProjectApplicationApprovalService(session_factory=env.sessions['eos'],authorization_source=env.oa,wc_client=SimpleNamespace(create_or_get=self.wc_service.create_or_get),project_agent_profile_policy_ref='policy://nex-platform/project-agent-lifecycle/v1')
        self.app.state.eos_project_application_service=EosProjectApplicationService(self.applications,env.oa,self.projects)
        self.app.state.eos_project_application_approval_service=self.approvals
        self.grants=SqlAlchemyOaProjectGrantRepository(env.sessions['oa']);self.inbox=SqlAlchemyOaProjectEntitlementInbox(env.sessions['oa'])
        gate=EosProjectAuthorizationGate(context_source=SqlAlchemyEosProjectAuthorizationContextSource(env.sessions['eos']),decision_source=OaProjectAuthorizationDecisionService(self.grants,env.oa))
        self.app.state.eos_project_operations=EosGovernedProjectService(session_factory=env.sessions['eos'],coordinator=SqlAlchemyEosBusinessTransactionCoordinator(env.sessions['eos']),authorization_source=env.oa,project_authorizer=gate,allow_legacy_project_create=False,project_agent_profile_policy_ref='policy://nex-platform/project-agent-lifecycle/v1')
        self.token=issue_mock_service_token(service_id='nex-ae-api',audience='nex-eos').access_token
    def control_evidence(self,q,contract,now):
        self.env.assert_environment();binding={k:q[k]for k in ('tenant_id','business_operation_id','tool_id','payload_hash','write_intent_hash')};binding.update(write_node_id=q['write_node_id'],contract_hash=contract.contract_hash)
        with self.env.engines['eos'].connect()as c:
            assert c.execute(text('SELECT count(*) FROM schema_migrations WHERE version=:version'),dict(version='2531_eos_project_application_lifecycle')).scalar_one()==1
        return dict(business=binding|dict(evidence_id='eos-version-'+q['execution_id'],evidence_ref='eos:postgresql:version-and-identity-guards',observed_at=now.isoformat(),expires_at=(now+timedelta(minutes=2)).isoformat(),provider_atomic_enforcement=True,mechanism='TRANSACTIONAL_REVALIDATION'),provider=dict(tool_id=q['tool_id'],contract_hash=contract.contract_hash,retention_policy='PROVIDER_DEFINED',provider_guarantee_ref='eos:postgresql:immutable-idempotency-and-optimistic-version',verified_at=now.isoformat(),guaranteed_until=(now+timedelta(days=8)).isoformat(),durable_duplicate_guarantee=True))
    async def execute(self,q):
        self.calls.append(q);args={k:v.value for k,v in q.arguments.items()};tool=q.tool_id;subject=args.pop('requester_subject_id');tenant=args.pop('tenant_id')
        assert subject==self.env.subject and tenant==self.env.tenant
        if tool=='PROJECT.PROJECT.CREATE':path='/internal/v1/projects'
        elif tool=='PROJECT.APPLICATION.CREATE':path='/internal/v2/project-applications'
        elif tool=='PROJECT.APPLICATION.SUBMIT':path='/internal/v2/project-applications/'+args.pop('project_request_code')+':submit'
        elif tool=='PROJECT.APPLICATION.REQUEST_APPROVAL':path='/internal/v2/project-applications/'+args.pop('project_request_code')+':request-approval'
        else:
            project=args['project_id'];path='/internal/v1/projects/'+project
            if tool=='PROJECT.PROJECT.DEACTIVATE':path+=':deactivate'
            elif tool=='PROJECT.MEMBERSHIP.ADD':path+='/memberships'
            elif tool=='PROJECT.MEMBERSHIP.ADD_MANY':path+='/memberships:add-many'
            elif tool=='PROJECT.MEMBERSHIP.REMOVE':path+='/memberships/'+args['target_subject_id']+':remove'
            else:raise ValueError('Unregistered protected operation')
            assert args.get('operation',tool)==tool
            args.update(tenant_id=tenant,requester_subject_id=subject,business_operation_id=q.business_operation_id,idempotency_key=q.idempotency_key,payload_hash=q.payload_hash,trace=dict(trace_id=q.execution_id,correlation_id=q.business_operation_id,causation_id=q.invocation_id))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url='http://eos.protected.test')as client:
            response=await client.post(path,json=args,headers={'Authorization':'Bearer '+self.token,'X-NeX-Tenant-Id':tenant,'X-NeX-Subject-Id':subject,'X-Service-ID':'nex-ae-api'})
        body=response.json();self.last=body;identity=WriteOutcomeIdentity.from_request(q)
        if response.status_code>=400:return WriteNotCommitted(identity,body.get('error_code','PROVIDER_REJECTED'),'Protected command rejected')
        if tool=='PROJECT.APPLICATION.CREATE':self.application=body;self.request_code=body['project_request_code']
        if tool.startswith('PROJECT.APPLICATION.'):reference='eos.project-application:'+self.app_id
        else:reference='eos.project:'+self.project
        return WriteCommitted(WriteResultEnvelope(identity,ValueEnvelope.complete(reference,STRING,DataClassification.INTERNAL),reference,None,datetime.now(UTC),()))
    def verify(self,q):
        reference=q['business_reference'];identifier=reference.split(':',1)[1]
        table='eos_project_application'if reference.startswith('eos.project-application:')else'eos_project';field='application_id'if table=='eos_project_application'else'project_id'
        with self.env.engines['eos'].connect()as c:matched=c.execute(text('SELECT count(*) FROM '+table+' WHERE tenant_id=:tenant AND '+field+'=:identifier'),dict(tenant=self.env.tenant,identifier=identifier)).scalar_one()==1
        data={k:v for k,v in q.items()if k!='identity'}|q['identity'];data['write_tool_id']=data.pop('tool_id');h='sha256:'+hashlib.sha256(b'NSL-POST-WRITE-VERIFY-V1\0'+canonical(data)).hexdigest()
        return dict(request_hash=h,business_reference=reference,matched=matched,evidence_ref='eos:authoritative-project-read',observed_at=datetime.now(UTC).isoformat(),reason_code=None if matched else'MISSING')
    def committee_decision(self,role):
        # The real approval service creates deterministic stage-specific WC records.
        with self.env.engines['wc'].connect()as c:
            identifier=c.execute(text("SELECT approval_work_item_id FROM wc_approval_work_item WHERE tenant_id=:tenant AND approval_domain='BUSINESS_FORMAL' AND state='PENDING' AND target_role_ref=:role"),dict(tenant=self.env.tenant,role=role)).scalar_one()
        ApprovalDecisionService(self.wc,authorizer=ApprovalDecisionAuthorizer(self.env.oa)).decide(tenant_id=self.env.tenant,approval_work_item_id=str(identifier),decision='APPROVE',decided_by=role)
        store=SqlAlchemyApprovalEventDeliveryStore(self.env.sessions['wc'])
        deliveries=[d for d in store.list_pending(limit=100)if d['work_item']['approval_domain']=='BUSINESS_FORMAL'and d['work_item']['tenant_id']==self.env.tenant]
        assert len(deliveries)==1
        result=self.approvals.ingest_wc_delivery(deliveries[0]);store.mark_delivered(deliveries[0]);return result
    def sync_authorization(self):
        outer=self
        class Transport:
            def publish(self,event):
                envelope={k:getattr(event,k)for k in ('event_id','tenant_id','business_operation_id','event_type','event_payload','event_payload_hash')}
                receipt=outer.inbox.apply_event(envelope)
                return EosOutboxPublishReceipt(event.event_id,event.event_payload_hash,'oa:postgresql:project-entitlement:'+event.event_id)
        pub=SqlAlchemyEosOutboxPublisher(self.env.sessions['eos']);count=0
        for _ in range(20):
            result=pub.publish_next(Transport(),tenant_id=self.env.tenant,event_types=('PROJECT_ENTITLEMENT_SNAPSHOT',))
            if result is None:break
            assert result.delivery_state=='PUBLISHED',result;count+=1
        return count
