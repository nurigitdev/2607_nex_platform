"""Explicit real PostgreSQL acceptance; skips do not count as acceptance."""
import asyncio
from datetime import UTC,date,datetime,timedelta
import os
from pathlib import Path
from uuid import uuid4
import httpx
import pytest
from sqlalchemy import text
from r14_protected_environment import environment,Assembly
from nex_ae_api.nsl_eos_write_execution import HttpEosWriteExecutionPort
from nex_eos import create_eos_app,EosCreateVoucherDraftService,EosVoucherAuthorizationClient,NvtProjectInput,ProjectInput,AccountInput
from r14_write_shadow_support import public_api
from nsl.core import record_type,STRING,DataClassification
from nsl.verification import VerificationRequest
from nsl.write_execution import WriteOutcomeIdentity
from nex_nsl_write_observation import wire
from nex_nsl_protected_write_host import digest
from nex_nsl_read_transport import canonical

pytestmark=pytest.mark.skipif(os.environ.get('NEX_R14_S04_PROTECTED')!='1',reason='Explicit R14-S04 PostgreSQL test enablement required')

class VoucherProvider:
    def __init__(self,env):
        self.env=env;self.calls=0;self.results=[];self.unknown=False;self.verification_reads=0
        urls=env.urls
        self.app=create_eos_app(environ=dict(NEX_EOS_SERVICE_ID='nex-eos',NEX_PROFILE='test',NEX_VERSION='2.1.0-r14-s04',NEX_BUILD_SHA='protected-native',NEX_EOS_DATABASE_URL=urls['NEX_EOS_TEST_DATABASE_URL'],NEX_SERVICE_TOKEN_ROLLOUT_PROFILE='TEST_MOCK'))
        self.runtime=self.app.state.eos_database_runtime;env.resources.append(self.runtime.engine)
        self.app.state.eos_voucher_command_service=EosCreateVoucherDraftService(coordinator=self.app.state.eos_business_transactions,vouchers=self.app.state.eos_vouchers,authorizer=EosVoucherAuthorizationClient(env.oa))
        self.project=str(uuid4());self.nvt=str(uuid4());self.debit=str(uuid4());self.credit=str(uuid4())
        self.app.state.eos_projects.create_nvt_project(NvtProjectInput(env.tenant,self.nvt,'NVT-'+env.tenant,'Protected Portfolio'))
        self.app.state.eos_projects.create_project(ProjectInput(env.tenant,self.project,'PROJ-'+env.tenant,'Protected Fixture',nvt_project_id=self.nvt))
        for identifier,category in [(self.debit,'EXPENSE'),(self.credit,'ASSET')]:self.app.state.eos_accounts.create_account(AccountInput(env.tenant,identifier,category+'-'+env.tenant,category,category,'GENERAL',date(2026,1,1)))
        from nex_runtime import issue_mock_service_token
        self.port=HttpEosWriteExecutionPort(public_api=public_api(),base_url='http://eos.protected.test',service_token=issue_mock_service_token(service_id='nex-ae-api',audience='nex-eos').access_token,transport=httpx.ASGITransport(app=self.app),result_type=record_type('VoucherDraft',voucher_no=STRING),result_classification=DataClassification.INTERNAL)
    def payload(self):
        return dict(schema_version='eos_create_voucher_draft_command.v1',tenant_id=self.env.tenant,requester_ref=dict(type='oa.user',id=self.env.subject),project_ref=dict(type='eos.project',id=self.project),voucher_type='GENERAL',transaction_date='2026-12-10',currency='KRW',description_text='Protected native execution',lines=[dict(line_no=i,account_ref=dict(type='eos.account',id=a),signed_amount=amount,economic_category=cat,description='Protected test line',evidence_refs=['protected-approval'])for i,a,amount,cat in [(1,self.debit,'100.00','TRAVEL'),(2,self.credit,'-100.00','CASH')]],attachments=[])
    def control_evidence(self,q,contract,now):
        self.env.assert_environment()
        with self.env.engines['eos'].connect()as c:
            assert c.execute(text('SELECT count(*) FROM eos_project WHERE tenant_id=:tenant AND project_id=:project'),dict(tenant=self.env.tenant,project=self.project)).scalar_one()==1
            assert c.execute(text('SELECT count(*) FROM eos_account WHERE tenant_id=:tenant AND account_id IN (:a,:b)'),dict(tenant=self.env.tenant,a=self.debit,b=self.credit)).scalar_one()==2
        binding={k:q[k]for k in ('tenant_id','business_operation_id','tool_id','payload_hash','write_intent_hash')};binding.update(write_node_id=q['write_node_id'],contract_hash=contract.contract_hash)
        return dict(business=binding|dict(evidence_id='eos-resource-check-'+q['execution_id'],evidence_ref='eos:transactional-voucher-resource-validation',observed_at=now.isoformat(),expires_at=(now+timedelta(minutes=2)).isoformat(),provider_atomic_enforcement=True,mechanism='TRANSACTIONAL_REVALIDATION'),provider=dict(tool_id=q['tool_id'],contract_hash=contract.contract_hash,retention_policy='PROVIDER_DEFINED',provider_guarantee_ref='eos:postgresql:business-operation-idempotency',verified_at=now.isoformat(),guaranteed_until=(now+timedelta(days=8)).isoformat(),durable_duplicate_guarantee=True))
    async def execute(self,q):
        self.calls+=1;r=await self.port.execute(q);self.results.append(r)
        if self.unknown:raise ConnectionError('Injected loss after actual provider completion')
        return r
    def verify(self,q):
        self.verification_reads+=1
        reference=q['business_reference'];identifier=reference.split(':',1)[1]
        with self.env.engines['eos'].connect()as c:matched=c.execute(text('SELECT count(*) FROM eos_voucher_draft WHERE tenant_id=:tenant AND voucher_id=:identifier'),dict(tenant=self.env.tenant,identifier=identifier)).scalar_one()==1
        # Frozen Core independently hashes the exact verification request projection.
        data={k:v for k,v in q.items()if k!='identity'}|q['identity'];data['write_tool_id']=data.pop('tool_id')
        h='sha256:'+__import__('hashlib').sha256(b'NSL-POST-WRITE-VERIFY-V1\0'+canonical(data)).hexdigest()
        return dict(request_hash=h,business_reference=reference,matched=matched,evidence_ref='eos:authoritative-voucher-read',observed_at=datetime.now(UTC).isoformat(),reason_code=None if matched else 'MISSING')


def test_actual_native_voucher_suspend_claim_commit_and_durable_receipts():
    with environment()as env:
        provider=VoucherProvider(env)
        a=Assembly(env,payload=provider.payload(),tool_id='FINANCE.CREATE_VOUCHER_DRAFT',scope='finance:voucher:write',provider=provider,verification=provider.verify,operation='CREATE_DRAFT',result_type=record_type('VoucherDraft',voucher_no=STRING).to_data())
        suspended=a.run('SUSPEND');assert suspended['transport']=='OK'and suspended['result']['status']=='OBSERVED',suspended
        assert suspended['result']['view']['phase']=='SUSPENDED'and provider.calls==0
        a.approve();result=a.run('RESUME')
        assert result['result']['status']=='OBSERVED',result
        view=result['result']['view'];assert view['failure_path']is None,(view,getattr(a,'approval_differences',None),a.ports.calls,a.timeline)
        assert view['outcome']['commit_state']=='COMMITTED'and view['verification']['status']=='VERIFIED',(view,provider.calls,[type(r).__name__ for r in provider.results],getattr(a,'last_port_error',None),view['outcome'].get('reason_code'))
        assert provider.calls==1
        with env.engines['ae'].connect()as c:
            assert c.execute(text('SELECT count(*) FROM ae_native_nsl_outcome WHERE tenant_id=:tenant'),dict(tenant=env.tenant)).scalar_one()==1
            assert c.execute(text('SELECT count(*) FROM ae_native_nsl_checkpoint WHERE tenant_id=:tenant AND consumed=TRUE'),dict(tenant=env.tenant)).scalar_one()==1
        duplicate=a.run('RESUME');assert duplicate['result']['status']=='ERROR'and provider.calls==1,duplicate
        # Persist only credential-free synthetic protocol observations for the
        # independent Oracle and native codec qualification; never live tokens.
        from nsl.data_protection import ensure_no_credential_material
        observation=dict(source=a.case['source'],catalog=a.case['frame']['catalog'],nso_hex=a.case['compiled'].nso_bytes.hex(),semantic_hash=a.case['compiled'].semantic_hash,payload=provider.payload(),frames=a.frames,transcript=a.transcript)
        ensure_no_credential_material(observation,'protected_write')
        report=Path('reports/r14-s04');report.mkdir(parents=True,exist_ok=True);(report/'voucher-protocol.json').write_bytes(canonical(observation))


def voucher_assembly(env,provider,**kw):
    return Assembly(env,payload=provider.payload(),tool_id='FINANCE.CREATE_VOUCHER_DRAFT',scope='finance:voucher:write',provider=provider,verification=provider.verify,operation='CREATE_DRAFT',result_type=record_type('VoucherDraft',voucher_no=STRING).to_data(),**kw)


@pytest.mark.parametrize('fault',['lost_commit_response','verification_failed','verification_authority_revoked','outcome_storage_failed','requested_storage_failed','policy_revision_changed','trust_tampered'])
def test_actual_protected_failure_boundaries(fault):
    with environment()as env:
        p=VoucherProvider(env);a=voucher_assembly(env,p)
        if fault=='trust_tampered':
            result=a.run('SUSPEND',mutate=lambda f:f.update(package_hex='00'+f['package_hex'][2:]));assert result['result']['status']=='ERROR',result
            assert p.calls==0
            with env.engines['ae'].connect()as c:assert c.execute(text('SELECT count(*) FROM ae_native_nsl_checkpoint')).scalar_one()==0
            return
        suspended=a.run('SUSPEND');assert suspended['result']['status']=='OBSERVED',suspended
        a.approve()
        if fault=='lost_commit_response':p.unknown=True
        if fault=='verification_failed':
            original=p.verify
            a.ports.verification=lambda q:original(q)|dict(matched=False,reason_code='INJECTED_MISMATCH')
        def unavailable(*_):raise ConnectionError('Injected receipt storage failure')
        if fault=='outcome_storage_failed':a.state.record_outcome=unavailable
        if fault=='requested_storage_failed':a.ports.requested.record_requested=unavailable
        if fault=='policy_revision_changed':
            original=a.ports.policy.authorize_write;calls=[]
            def revoke(q):
                value=original(q);calls.append(1)
                if len(calls)==1:
                    member=env.oa.registry.get_membership(tenant_id=env.tenant,subject_id=env.subject)
                    env.oa.registry.replace_authority(tenant_id=env.tenant,subject_id=env.subject,payload=dict(expected_revision=member['membership']['revision'],roles=['employee'],scopes=[s for s in SCOPES if s!='finance:voucher:write']))
                return value
            from r14_protected_environment import SCOPES
            a.ports.policy.authorize_write=revoke
        if fault=='verification_authority_revoked':
            original_record=a.state.record_outcome
            def revoke_after_durable_outcome(*args):
                receipt=original_record(*args)
                member=env.oa.registry.get_membership(tenant_id=env.tenant,subject_id=env.subject)
                from r14_protected_environment import SCOPES
                env.oa.registry.replace_authority(tenant_id=env.tenant,subject_id=env.subject,payload=dict(expected_revision=member['membership']['revision'],roles=['employee'],scopes=[s for s in SCOPES if s!='finance:voucher:write']))
                return receipt
            a.state.record_outcome=revoke_after_durable_outcome
        result=a.run('RESUME');assert result['transport']=='OK',result
        view=result['result']['view'];assert view is not None,result
        committed=fault in ('lost_commit_response','verification_failed','verification_authority_revoked','outcome_storage_failed')
        assert p.calls==int(committed),(fault,result,getattr(a,'last_port_error',None))
        with env.engines['eos'].connect()as c:assert c.execute(text('SELECT count(*) FROM eos_voucher_draft WHERE tenant_id=:tenant'),dict(tenant=env.tenant)).scalar_one()==int(committed)
        assert result['automatic_write_retries']==0 and view['automatic_write_retries']==0
        if fault=='lost_commit_response':
            assert view['outcome']['commit_state']=='UNKNOWN_COMMIT_STATE'and view['result']['status']=='RECONCILIATION_REQUIRED',view
        elif fault=='verification_failed':
            assert view['outcome']['commit_state']=='COMMITTED'and view['verification']['status']=='FAILED',view
        elif fault=='verification_authority_revoked':
            assert view['outcome']['commit_state']=='COMMITTED'and view['verification']['status']!='VERIFIED'and p.verification_reads==0,view
        else:assert view['failure_path']is not None,view
        with env.engines['ae'].connect()as c:
            expected=int(fault in ('lost_commit_response','verification_failed','verification_authority_revoked'))
            assert c.execute(text('SELECT count(*) FROM ae_native_nsl_outcome')).scalar_one()==expected


def test_durable_cold_resume_and_cross_execution_duplicate_and_payload_conflict():
    with environment()as env:
        p=VoucherProvider(env);a=voucher_assembly(env,p)
        assert a.run('SUSPEND')['result']['status']=='OBSERVED';a.approve()
        # Discard all parent-process transient resume metadata. The checkpoint
        # and approval decision must be reconstructed from their actual stores.
        a.ports.version=None;a.ports.intent=None;a.ports.approval_request_id='discarded-transient-id'
        first=a.run('RESUME');assert first['result']['view']['outcome']['commit_state']=='COMMITTED',first
        for changed in (False,True):
            payload=p.payload()
            if changed:payload['description_text']='Different payload under the same business operation'
            b=Assembly(env,payload=payload,tool_id='FINANCE.CREATE_VOUCHER_DRAFT',scope='finance:voucher:write',provider=p,verification=p.verify,operation='CREATE_DRAFT',result_type=record_type('VoucherDraft',voucher_no=STRING).to_data(),business=a.business)
            assert b.run('SUSPEND')['result']['status']=='OBSERVED';b.approve();result=b.run('RESUME')
            assert result['result']['view']['failure_path']is not None and p.calls==1,result
            assert result['automatic_write_retries']==0
        with env.engines['eos'].connect()as c:assert c.execute(text('SELECT count(*) FROM eos_voucher_draft')).scalar_one()==1


def native_apply(env,provider,payload,tool,scope,operation='CREATE'):
    a=Assembly(env,payload=payload,tool_id=tool,scope=scope,provider=provider,verification=provider.verify,operation=operation)
    suspended=a.run('SUSPEND');assert suspended['result']['status']=='OBSERVED',suspended
    a.approve();result=a.run('RESUME');assert result['result']['status']=='OBSERVED',result
    view=result['result']['view'];assert view['failure_path']is None,(view,getattr(a,'last_port_error',None))
    from nsl.data_protection import ensure_no_credential_material
    observation=dict(source=a.case['source'],catalog=a.case['frame']['catalog'],nso_hex=a.case['compiled'].nso_bytes.hex(),semantic_hash=a.case['compiled'].semantic_hash,payload=payload,frames=a.frames,transcript=a.transcript)
    ensure_no_credential_material(observation,'protected_write');out=Path('reports/r14-s04/oracle-inputs');out.mkdir(parents=True,exist_ok=True);(out/(tool+'.json')).write_bytes(canonical(observation))
    return a,view


def test_actual_current_project_application_committee_membership_and_deactivate():
    from r14_project_provider import ProjectProvider
    with environment()as env:
        p=ProjectProvider(env);base=dict(tenant_id=env.tenant,requester_subject_id=env.subject)
        payload=base|dict(application_id=p.app_id,purpose_type='D',name='Native approved Project',project_owner_subject_id=env.subject,project_manager_subject_id='member-a',nvt_project_id=p.nvt,currency='KRW',initial_members=[])
        _,view=native_apply(env,p,payload,'PROJECT.APPLICATION.CREATE','project:application:create','CREATE_DRAFT')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        _,view=native_apply(env,p,base|dict(project_request_code=p.request_code,expected_version=p.application['version']),'PROJECT.APPLICATION.SUBMIT','project:application:submit','UPDATE')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        submitted=p.last
        _,view=native_apply(env,p,base|dict(project_request_code=p.request_code,expected_version=submitted['version'],approval_policy_id=p.policy_id),'PROJECT.APPLICATION.REQUEST_APPROVAL','project:application:request-approval')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        with env.engines['eos'].connect()as c:assert c.execute(text('SELECT count(*) FROM eos_project WHERE tenant_id=:tenant'),dict(tenant=env.tenant)).scalar_one()==0
        first=p.committee_decision('TEAM_LEAD');assert first['application_state']!='APPROVED'
        final=p.committee_decision('CEO');assert final['application_state']=='APPROVED',final
        with env.engines['eos'].connect()as c:
            row=c.execute(text('SELECT project_id,origin,status,project_code FROM eos_project WHERE tenant_id=:tenant'),dict(tenant=env.tenant)).mappings().one()
            assert row['origin']=='APPROVED_APPLICATION'and row['status']=='ACTIVE'
            p.project=str(row['project_id']);assert row['project_code']==final['approved_project_code']
        assert p.sync_authorization()>=1
        # All subsequent business mutations also run through native approval/claim.
        membership=base|dict(operation='PROJECT.MEMBERSHIP.ADD',project_id=p.project,target_subject_id='member-b',project_membership_id=str(uuid4()),member_role='MEMBER')
        _,view=native_apply(env,p,membership,'PROJECT.MEMBERSHIP.ADD','project:membership:manage')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        p.sync_authorization()
        batch=base|dict(project_id=p.project,target_subject_ids=['member-a','member-b'],member_role='MEMBER',resolution_evidence_hash='sha256:'+'a'*64)
        _,view=native_apply(env,p,batch,'PROJECT.MEMBERSHIP.ADD_MANY','project:membership:manage')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        p.sync_authorization()
        _,view=native_apply(env,p,base|dict(operation='PROJECT.MEMBERSHIP.REMOVE',project_id=p.project,target_subject_id='member-b'),'PROJECT.MEMBERSHIP.REMOVE','project:membership:manage','UPDATE')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        p.sync_authorization()
        with env.engines['eos'].connect()as c:
            member=c.execute(text('SELECT status FROM eos_project_member WHERE tenant_id=:tenant AND subject_id=:subject'),dict(tenant=env.tenant,subject='member-b')).scalar_one();assert member=='REMOVED'
        _,view=native_apply(env,p,base|dict(operation='PROJECT.PROJECT.DEACTIVATE',project_id=p.project,expected_version=1),'PROJECT.PROJECT.DEACTIVATE','project:project:admin','UPDATE')
        assert view['outcome']['commit_state']=='COMMITTED',(view,p.last)
        with env.engines['eos'].connect()as c:assert c.execute(text('SELECT status FROM eos_project WHERE tenant_id=:tenant AND project_id=:project'),dict(tenant=env.tenant,project=p.project)).scalar_one()=='INACTIVE'
        assert len(p.calls)==7
        # The installed retirement remains a negative; no legacy switch is enabled.
        _,view=native_apply(env,p,base|dict(operation='PROJECT.PROJECT.CREATE',project_id=str(uuid4())),'PROJECT.PROJECT.CREATE','project:project:create')
        assert view['outcome']['commit_state']=='NOT_COMMITTED'and view['outcome']['reason_code']=='EOS_PROJECT_DIRECT_CREATE_RETIRED',view
