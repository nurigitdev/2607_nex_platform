"""Explicit delivery recovery from validated durable data; no execution ports."""
from __future__ import annotations
from datetime import UTC,datetime,timedelta
from hashlib import sha256
import json
from uuid import NAMESPACE_URL,uuid5
from sqlalchemy import text
from nex_nsl_primary_host import NativePrimaryError
from nex_nsl_read_transport import canonical
from nex_nsl_primary_validation import delivery_evidence
from .nsl_native_primary_store import PROFILE
from .step_results import build_step_result,persist_step_result_in_session,load_step_result_by_step

ACTION='DELIVER_STORED_RESULT'
PHASES=('READ','SUSPEND','RESUME')


def instant(value):
    try:
        v=value if isinstance(value,datetime)else datetime.fromisoformat(value.replace('Z','+00:00'))
        if v.tzinfo is None:
            raise ValueError()
        return v.astimezone(UTC)
    except (ValueError,TypeError,AttributeError):raise NativePrimaryError('$.delivery.clock')from None


class NativeResultDelivery:
    """Host-injected storage/current-authority dependencies only.

    Recovery is explicitly queued, not an automatic runtime retry. Atomic
    delivery preserves the original Result/Audit/receipt and publishes no data
    without current authority, source admission and a real Queue lease.
    """
    def __init__(self,*,environment,store,admission_sha256,current_principal,authorize_read,validate_plan,terminal_progress,clock=lambda:datetime.now(UTC)):
        if environment not in ('local_mock','test')or admission_sha256!=store.binding['admission_sha256']:
            raise NativePrimaryError('$.delivery.admission')
        if any(not callable(v)for v in (current_principal,authorize_read,validate_plan,terminal_progress,clock)):
            raise NativePrimaryError('$.delivery.configuration')
        self.environment=environment;self.store=store;self.admission=admission_sha256;self.current=current_principal;self.check_read=authorize_read;self.check_plan=validate_plan;self.progress=terminal_progress;self.clock=clock
    def _authorize(self):
        self.store.authorize();self.check_read(self.current(),self.store.binding)
        if self.store.binding['admission_sha256']!=self.admission:
            raise NativePrimaryError('$.delivery.admission')
    def enqueue(self,jobs,*,phase):
        self._authorize()
        if phase not in PHASES or(self.environment!='test'and phase!='READ'):
            raise NativePrimaryError('$.delivery.phase')
        result=self.store.load(phase)
        if result is None:
            raise NativePrimaryError('$.delivery.result_missing')
        h=sha256(canonical(result)).hexdigest();b=self.store.binding
        identity=sha256(canonical(dict(binding=b,phase=phase,result_hash=h))).hexdigest();job_id=str(uuid5(NAMESPACE_URL,'nex:dev-test-native-delivery:'+identity))
        old=jobs.get(b['tenant_id'],job_id);stamp=instant(self.clock()).isoformat()
        payload=dict(native_action=ACTION,native_phase=phase,native_binding_hash=sha256(canonical(b)).hexdigest(),native_result_hash=h)
        return jobs.enqueue_unique(tenant_id=b['tenant_id'],runtime_job_id=job_id,job_type='CONTINUE_EXECUTION',execution_id=b['agent_execution_id'],executable_step_id=b['executable_step_id'],dedup_key='native:delivery:'+identity,run_after=old['run_after']if old else stamp,payload=payload,correlation_id='native:delivery:'+b['execution_id'],causation_id=None,now=stamp)
    def recover(self,claim):
        try:return self._recover(claim)
        except NativePrimaryError:raise
        except Exception:raise NativePrimaryError('$.delivery.integrity')from None
    def _recover(self,claim):
        self._authorize();b=self.store.binding;params=self.store.params;j=claim.job;a=claim.attempt;payload=j.get('payload',{});phase=payload.get('native_phase');now=instant(self.clock());stamp=now.isoformat()
        expected=dict(native_action=ACTION,native_phase=phase,native_binding_hash=sha256(canonical(b)).hexdigest(),native_result_hash=payload.get('native_result_hash'))
        if phase not in PHASES or payload!=expected or(self.environment!='test'and phase!='READ'):
            raise NativePrimaryError('$.delivery.payload')
        if j['tenant_id']!=b['tenant_id']or j['execution_id']!=b['agent_execution_id']or j['executable_step_id']!=b['executable_step_id']or j['job_type']!='CONTINUE_EXECUTION'or j['wait_id']is not None:
            raise NativePrimaryError('$.delivery.identity')
        with self.store.sessions()as s,s.begin():
            self.store._lock(s);self._authorize()
            active=s.execute(text('SELECT * FROM ae_runtime_job WHERE tenant_id=:tenant AND runtime_job_id=:job'),dict(params,job=j['runtime_job_id'])).mappings().one_or_none()
            if active is None or active['state']!='RUNNING'or active['lease_owner']!=a['worker_id']or active['lease_token']!=a['lease_token']or instant(active['lease_until'])<=now:
                raise NativePrimaryError('$.delivery.lease')
            actual_payload=active['payload_json'];actual_payload=json.loads(actual_payload)if isinstance(actual_payload,str)else dict(actual_payload)
            if actual_payload!=payload or active['job_type']!='CONTINUE_EXECUTION'or active['wait_id']is not None or str(active['executable_step_id'])!=b['executable_step_id']or str(active['execution_id'])!=b['agent_execution_id']or int(active['attempt_no'])!=a['attempt_no']:
                raise NativePrimaryError('$.delivery.job')
            attempt=s.execute(text('SELECT * FROM ae_runtime_job_attempt WHERE tenant_id=:tenant AND runtime_job_id=:job AND attempt_no=:number'),dict(params,job=j['runtime_job_id'],number=a['attempt_no'])).mappings().one_or_none()
            if attempt is None or attempt['outcome']!='RUNNING'or attempt['lease_token']!=a['lease_token']or attempt['worker_id']!=a['worker_id']:
                raise NativePrimaryError('$.delivery.attempt')
            row=s.execute(text('SELECT * FROM ae_native_primary_run WHERE tenant_id=:tenant AND execution_id=:execution AND phase=:phase'),dict(params,phase=phase)).mappings().one_or_none()
            if row is None:
                raise NativePrimaryError('$.delivery.result_missing')
            result=self.store.check_execution(self.store._open(row['body'],'result:'+phase),b);h=sha256(canonical(result)).hexdigest();state=self.store.worker_state(result)
            if row['result_hash']!=h or payload['native_result_hash']!=h or row['worker_state']!=state or row['runtime_status']!=result['result_envelope']['runtime_result']['status']:
                raise NativePrimaryError('$.delivery.result_hash')
            source=s.execute(text('SELECT * FROM ae_native_primary_attempt WHERE tenant_id=:tenant AND execution_id=:execution AND phase=:phase'),dict(params,phase=phase)).mappings().one_or_none()
            if source is None:
                raise NativePrimaryError('$.delivery.original_attempt')
            source_job=s.execute(text('SELECT * FROM ae_runtime_job WHERE tenant_id=:tenant AND runtime_job_id=:id'),dict(params,id=source['runtime_job_id'])).mappings().one_or_none()
            if source_job is None:
                raise NativePrimaryError('$.delivery.original_job')
            if source_job['state']=='RUNNING'and instant(source_job['lease_until'])>now:
                raise NativePrimaryError('$.delivery.source_active')
            fault=s.execute(text('SELECT result_hash,body FROM ae_native_primary_delivery_fault WHERE tenant_id=:tenant AND execution_id=:execution AND phase=:phase'),dict(params,phase=phase)).mappings().one_or_none()
            if fault is not None:
                checked=self.store._open(fault['body'],'delivery-fault:'+phase)
                if fault['result_hash']!=h or checked['native_result_hash']!='sha256:'+h:
                    raise NativePrimaryError('$.delivery.fault_binding')
            evidence=delivery_evidence(result,b)
            if evidence is not None:
                identity=evidence['identity']
                outcome=s.execute(text('SELECT * FROM ae_native_nsl_outcome WHERE tenant_id=:tenant AND execution_id=:execution AND invocation_id=:invocation'),dict(params,invocation=identity['invocation_id'])).mappings().one_or_none()
                requested=s.execute(text('SELECT * FROM ae_nsl_write_evidence WHERE tenant_id=:tenant AND nsl_execution_id=:execution AND invocation_id=:invocation'),dict(params,invocation=identity['invocation_id'])).mappings().one_or_none()
                if outcome is None or requested is None:
                    raise NativePrimaryError('$.delivery.receipt_missing')
                raw=bytes(outcome['body'])
                if outcome['record_hash']!=evidence['record_hash']or outcome['requested_record_hash']!=evidence['requested_record_hash']or sha256(raw).hexdigest()!=outcome['body_sha256']or json.loads(raw)!=evidence['body']or requested['record_hash']!=evidence['requested_record_hash']:
                    raise NativePrimaryError('$.delivery.receipt_hash')
                fields={'tenant_id':'tenant_id','business_operation_id':'business_operation_id','invocation_id':'invocation_id','node_id':'write_node_id','tool_id':'tool_id','idempotency_key':'idempotency_key','payload_hash':'payload_hash','approval_request_id':'approval_request_id','write_intent_hash':'write_intent_hash'}
                if any(requested[column]!=identity[key]for key,column in fields.items()):
                    raise NativePrimaryError('$.delivery.receipt_identity')
            snapshot=s.execute(text('SELECT * FROM ae_native_primary_snapshot WHERE tenant_id=:tenant AND execution_id=:execution'),params).mappings().one_or_none()
            if snapshot is None:
                raise NativePrimaryError('$.delivery.job_snapshot')
            original=self.store.check_snapshot(self.store._open(snapshot['body'],'snapshot'),b)
            if original['value_hash']!=snapshot['value_hash']or sha256(canonical(original['value']['inputs'])).hexdigest()!=b['input_hash']:
                raise NativePrimaryError('$.delivery.job_hash')
            days=original['value']['data_policy']['snapshot_retention_days'];created=instant(snapshot['created_at'])
            try:expires=created+timedelta(days=days)
            except (OverflowError,TypeError):raise NativePrimaryError('$.delivery.retention')from None
            if type(days)is not int or days<=0 or now<created or now>=expires:
                raise NativePrimaryError('$.delivery.expired')
            step=s.execute(text('SELECT * FROM ae_executable_step WHERE tenant_id=:tenant AND executable_step_id=:step'),dict(params,step=b['executable_step_id'])).mappings().one_or_none()
            plan=s.execute(text('SELECT plan_json,plan_hash FROM ae_executable_plan WHERE tenant_id=:tenant AND executable_plan_id=:plan'),dict(params,plan=b['executable_plan_id'])).mappings().one_or_none()
            if step is None or plan is None:
                raise NativePrimaryError('$.delivery.plan')
            document=json.loads(plan['plan_json'])if isinstance(plan['plan_json'],str)else dict(plan['plan_json']);document=self.check_plan(document)
            if document['executable_plan_hash']!=plan['plan_hash']or document['execution_id']!=b['agent_execution_id']:
                raise NativePrimaryError('$.delivery.plan')
            matches=[v for v in document['steps']if v['executable_step_id']==b['executable_step_id']]
            if len(matches)!=1:
                raise NativePrimaryError('$.delivery.step')
            compiled=matches[0];binding=compiled['skill_binding'];stored=step['skill_binding_json'];stored=json.loads(stored)if isinstance(stored,str)else dict(stored)
            if stored!=binding or binding['backend_profile']!=PROFILE or binding['skill_id']!=b['skill_id']or binding['exact_skill_version']!=b['skill_version']or binding['skill_semantic_hash']!=b['semantic_hash']or binding['package_hash']!=b['package_hash']or binding['host_admission_sha256']!=self.admission or compiled['step_contract_hash']!=b['step_contract_hash']or step['step_contract_hash']!=b['step_contract_hash']or str(step['executable_plan_id'])!=b['executable_plan_id']or str(step['agent_execution_id'])!=b['agent_execution_id']:
                raise NativePrimaryError('$.delivery.step_binding')
            if s.execute(text('SELECT 1 FROM ae_native_primary_delivery WHERE tenant_id=:tenant AND execution_id=:execution AND phase=:phase'),dict(params,phase=phase)).first():
                raise NativePrimaryError('$.delivery.already_delivered')
            if step['state']not in ('BLOCKED','RECONCILIATION_REQUIRED','RUNNING','WAITING','SUCCEEDED','FAILED','CANCELLED'):
                raise NativePrimaryError('$.delivery.step_state')
            if step['executor_kind']!='LOCAL_SKILL'or step['output_contract_ref']!='contract://nex/ae/native-primary-result/v1':
                raise NativePrimaryError('$.delivery.step_contract')
            agent=s.execute(text('SELECT state,phase,principal_id,version FROM ae_agent_execution WHERE tenant_id=:tenant AND agent_execution_id=:id'),dict(params,id=b['agent_execution_id'])).mappings().one_or_none()
            latest=s.execute(text('SELECT executable_plan_id FROM ae_executable_plan WHERE tenant_id=:tenant AND agent_execution_id=:id ORDER BY executable_plan_version DESC LIMIT 1'),dict(params,id=b['agent_execution_id'])).scalar_one_or_none()
            if agent is None or agent['principal_id']!=b['subject_id']or agent['state']not in ('RUNNING','BLOCKED','RECONCILIATION_REQUIRED','WAITING_APPROVAL')or str(latest)!=b['executable_plan_id']:
                raise NativePrimaryError('$.delivery.agent')
            rows=s.execute(text('SELECT * FROM ae_native_primary_progress WHERE tenant_id=:tenant AND execution_id=:execution ORDER BY sequence'),params).mappings().all()
            if [v['sequence']for v in rows]not in ([1,2,3],[1,2,3,4]):
                raise NativePrimaryError('$.delivery.progress')
            for v in rows:
                event=self.store.check_progress(self.store._open(v['body'],'progress:'+str(v['sequence'])),b)
                if sha256(canonical(event)).hexdigest()!=v['event_hash']or event['sequence']!=v['sequence']or event['state']!=v['state']or(v['sequence']<4 and event['state']!={1:'STARTED',2:'SKILL_RESOLVED',3:'RUNNING'}[v['sequence']]):
                    raise NativePrimaryError('$.delivery.progress_integrity')
            terminal=self.progress(result,b)
            if terminal is not None:
                if len(rows)==4:
                    if event!=terminal:
                        raise NativePrimaryError('$.delivery.terminal_progress')
                else:s.execute(text('INSERT INTO ae_native_primary_progress(tenant_id,execution_id,sequence,state,event_hash,body)VALUES(:tenant,:execution,4,:state,:hash,:body)'),dict(params,state=terminal['state'],hash=sha256(canonical(terminal)).hexdigest(),body=self.store._seal(terminal,'progress:4')))
            elif len(rows)!=3:
                raise NativePrimaryError('$.delivery.wait_progress')
            ref='AE:NATIVE_RESULT:'+b['execution_id']+':'+phase;step_ref=None
            if state not in ('WAITING','RECONCILIATION_REQUIRED'):
                existing=load_step_result_by_step(s,b['tenant_id'],b['executable_step_id'])
                projection=dict(native_result_ref=ref,result_hash='sha256:'+h,backend_profile=PROFILE,runtime_status=row['runtime_status'])
                if existing is not None:
                    if existing['status']!=state or existing['result_payload']!=projection:
                        raise NativePrimaryError('$.delivery.step_result')
                    step_result=existing
                else:
                    started=s.execute(text('SELECT started_at FROM ae_native_primary_attempt WHERE tenant_id=:tenant AND execution_id=:execution AND phase=:phase'),dict(params,phase=phase)).scalar_one_or_none()
                    if started is None:
                        raise NativePrimaryError('$.delivery.original_attempt')
                    step_result=build_step_result(step_result_id=str(uuid5(NAMESPACE_URL,'nex:native-delivery:'+b['execution_id']+':'+phase+':'+h)),execution_id=b['agent_execution_id'],executable_plan_id=b['executable_plan_id'],executable_step_id=b['executable_step_id'],compiled_step_key=step['compiled_step_key'],logical_step_ref=step['logical_step_id'],attempt_no=a['attempt_no'],status=state,result_contract_ref=step['output_contract_ref'],result_payload=projection,started_at=instant(started).isoformat(),completed_at=stamp,executor_kind='LOCAL_SKILL',business_operation_id=b['business_operation_id'],evidence_refs=(ref,),error_ref=None if state=='SUCCEEDED'else ref)
                    step_result=persist_step_result_in_session(s,b['tenant_id'],step_result)
                step_ref='AE:STEP_RESULT:'+step_result['step_result_id']
            changed=s.execute(text('UPDATE ae_executable_step SET state=:state,result_ref=:ref,completed_at=CASE WHEN :terminal=1 THEN COALESCE(completed_at,:completed) ELSE completed_at END,version=version+1,updated_at=:now WHERE tenant_id=:tenant AND executable_step_id=:step AND version=:version'),dict(params,state=state,ref=step_ref,terminal=int(step_ref is not None),completed=step_result['completed_at']if step_ref is not None else None,now=stamp,step=b['executable_step_id'],version=step['version']))
            if changed.rowcount!=1:
                raise NativePrimaryError('$.delivery.conflict')
            agent_state='WAITING_APPROVAL'if state=='WAITING'else'RECONCILIATION_REQUIRED'if state=='RECONCILIATION_REQUIRED'else'RUNNING'
            updated_agent=s.execute(text("UPDATE ae_agent_execution SET state=:state,phase=:phase,version=version+1,updated_at=:now WHERE tenant_id=:tenant AND agent_execution_id=:agent AND version=:version"),dict(params,state=agent_state,phase='STEP_EXECUTION'if state in ('WAITING','RECONCILIATION_REQUIRED')else'RESULT_VERIFY',now=stamp,agent=b['agent_execution_id'],version=agent['version']))
            if updated_agent.rowcount!=1:
                raise NativePrimaryError('$.delivery.agent_conflict')
            done=s.execute(text("UPDATE ae_runtime_job SET state='DONE',lease_owner=NULL,lease_token=NULL,lease_until=NULL,updated_at=:now WHERE tenant_id=:tenant AND runtime_job_id=:job AND state='RUNNING'AND lease_token=:token"),dict(params,now=stamp,job=j['runtime_job_id'],token=a['lease_token']))
            ended=s.execute(text("UPDATE ae_runtime_job_attempt SET outcome='DONE',ended_at=:now WHERE tenant_id=:tenant AND runtime_job_id=:job AND attempt_no=:number AND outcome='RUNNING'AND lease_token=:token"),dict(params,now=stamp,job=j['runtime_job_id'],number=a['attempt_no'],token=a['lease_token']))
            if done.rowcount!=1 or ended.rowcount!=1:
                raise NativePrimaryError('$.delivery.queue_conflict')
            if source_job['state']=='RUNNING':
                s.execute(text("UPDATE ae_runtime_job SET state='FAILED',lease_owner=NULL,lease_token=NULL,lease_until=NULL,updated_at=:now WHERE tenant_id=:tenant AND runtime_job_id=:id AND state='RUNNING'"),dict(params,id=source['runtime_job_id'],now=stamp))
                s.execute(text("UPDATE ae_runtime_job_attempt SET outcome='FAILED',ended_at=:now,error_ref='ae.native_primary.delivery_recovered',retry_disposition_ref='DO_NOT_RETRY'WHERE tenant_id=:tenant AND runtime_job_id=:id AND outcome='RUNNING'"),dict(params,id=source['runtime_job_id'],now=stamp))
            wait_ref=None
            if state=='WAITING':
                info=result['result_envelope']['runtime_result']['suspension']
                wait_ref='AE:NATIVE_WAIT:'+b['execution_id']+':'+str(info['checkpoint_version'])+':'+info['approval_request_id']
            receipt=dict(native_wait_ref=wait_ref,backend_profile=PROFILE,phase=phase,disposition=state,native_result_ref=ref,native_result_hash='sha256:'+h,step_result_ref=step_ref,runtime_job_id=j['runtime_job_id'],runtime_job_state='DONE',automatic_write_retries=0,provider_calls=0,content_included=False)
            s.execute(text('INSERT INTO ae_native_primary_delivery(tenant_id,execution_id,phase,result_hash,body)VALUES(:tenant,:execution,:phase,:hash,:body)'),dict(params,phase=phase,hash=h,body=self.store._seal(receipt,'delivery:'+phase)))
        return receipt
