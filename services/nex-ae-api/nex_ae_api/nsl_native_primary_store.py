"""AE-owned native binding/progress/result storage with authenticated sealing."""
from __future__ import annotations
import hashlib,json,os
from datetime import UTC,datetime
from uuid import UUID
from uuid import uuid4
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import text
from nex_nsl_primary_host import NativePrimaryError
from nex_nsl_read_transport import canonical
from .step_results import build_step_result,persist_step_result_in_session

PROFILE='DEV_TEST_RUST_PRIMARY'
BINDING_FIELDS={'tenant_id','execution_id','agent_execution_id','executable_plan_id','executable_step_id','business_operation_id','skill_id','skill_version','semantic_hash','package_hash','admission_sha256','subject_id','input_hash','step_contract_hash','backend_profile'}

class NativePrimaryStore:
    def __init__(self,sessions,*,binding,key,authorize,validate_progress,validate_execution,validate_snapshot,worker_state):
        if set(binding)!=BINDING_FIELDS or binding['backend_profile']!=PROFILE or type(key)is not bytes or len(key)!=32 or not callable(authorize):
            raise NativePrimaryError('$.binding')
        for k in ('agent_execution_id','executable_plan_id','executable_step_id'):
            try:UUID(binding[k])
            except (ValueError,TypeError,AttributeError):raise NativePrimaryError('$.binding.identity')from None
        self.sessions=sessions;self.binding=json.loads(canonical(binding));self.key=AESGCM(key);self.authorize=authorize;self.check_progress=validate_progress;self.check_execution=validate_execution;self.check_snapshot=validate_snapshot;self.worker_state=worker_state
        self.params={'tenant':binding['tenant_id'],'execution':binding['execution_id']}
    def _aad(self,label):return canonical(dict(self.params,label=label,profile=PROFILE))
    def _seal(self,value,label):
        raw=canonical(value)
        if not 0<len(raw)<=8_388_608:
            raise NativePrimaryError('$.store.bytes')
        nonce=os.urandom(12);return nonce+self.key.encrypt(nonce,raw,self._aad(label))
    def _open(self,body,label):
        try:
            raw=self.key.decrypt(bytes(body[:12]),bytes(body[12:]),self._aad(label));return json.loads(raw)
        except Exception:raise NativePrimaryError('$.store.integrity')from None
    def _lock(self,session):
        sql='SELECT binding_hash,body FROM ae_native_primary_binding WHERE tenant_id=:tenant AND execution_id=:execution'
        if session.bind.dialect.name=='postgresql':
            sql+=' FOR UPDATE'
        row=session.execute(text(sql),self.params).mappings().one_or_none()
        if row is None or row['binding_hash']!=hashlib.sha256(canonical(self.binding)).hexdigest() or self._open(row['body'],'binding')!=self.binding:
            raise NativePrimaryError('$.store.binding')
    def bind(self):
        self.authorize()
        data=self.binding;raw=canonical(data);digest=hashlib.sha256(raw).hexdigest()
        with self.sessions()as s,s.begin():
            step=s.execute(text('SELECT agent_execution_id,executable_plan_id,step_contract_hash FROM ae_executable_step WHERE tenant_id=:tenant AND executable_step_id=:step'),dict(self.params,step=data['executable_step_id'])).mappings().one_or_none()
            if step is None or str(step['agent_execution_id'])!=data['agent_execution_id']or str(step['executable_plan_id'])!=data['executable_plan_id']or step['step_contract_hash']!=data['step_contract_hash']:
                raise NativePrimaryError('$.binding.step')
            s.execute(text('INSERT INTO ae_native_primary_binding (tenant_id,execution_id,agent_execution_id,executable_plan_id,executable_step_id,business_operation_id,backend_profile,binding_hash,body) VALUES (:tenant,:execution,:agent,:plan,:step,:business,:profile,:hash,:body) ON CONFLICT (tenant_id,execution_id) DO NOTHING'),dict(self.params,agent=data['agent_execution_id'],plan=data['executable_plan_id'],step=data['executable_step_id'],business=data['business_operation_id'],profile=PROFILE,hash=digest,body=self._seal(data,'binding')))
            self._lock(s)
        return digest
    def snapshot(self,value):
        self.authorize();value=self.check_snapshot(value,self.binding)
        with self.sessions()as s,s.begin():
            self._lock(s)
            row=s.execute(text('SELECT value_hash FROM ae_native_primary_snapshot WHERE tenant_id=:tenant AND execution_id=:execution'),self.params).one_or_none()
            if row is not None:
                if row[0]!=value['value_hash']:
                    raise NativePrimaryError('$.snapshot.conflict')
            else:
                s.execute(text('INSERT INTO ae_native_primary_snapshot (tenant_id,execution_id,value_hash,body) VALUES (:tenant,:execution,:hash,:body)'),dict(self.params,hash=value['value_hash'],body=self._seal(value,'snapshot')))
        return dict(value_hash=value['value_hash'],durable=True,durable_ref='AE:NATIVE_SNAPSHOT:'+self.binding['execution_id'])
    def progress(self,value):
        self.authorize();value=self.check_progress(value,self.binding);seq=value['sequence'];state=value['state'];expected={1:'STARTED',2:'SKILL_RESOLVED',3:'RUNNING'}
        if seq not in (1,2,3,4)or(seq<4 and state!=expected[seq])or(seq==4 and state not in ('COMPLETED','FAILED')):
            raise NativePrimaryError('$.progress.order')
        with self.sessions()as s,s.begin():
            self._lock(s);latest=s.execute(text('SELECT max(sequence) FROM ae_native_primary_progress WHERE tenant_id=:tenant AND execution_id=:execution'),self.params).scalar_one()
            if seq!=(latest or 0)+1:
                raise NativePrimaryError('$.progress.sequence')
            if not s.execute(text('SELECT 1 FROM ae_native_primary_snapshot WHERE tenant_id=:tenant AND execution_id=:execution'),self.params).first():
                raise NativePrimaryError('$.progress.snapshot')
            if seq==4:
                row=s.execute(text("SELECT phase,result_hash,body FROM ae_native_primary_run WHERE tenant_id=:tenant AND execution_id=:execution ORDER BY CASE WHEN phase='RESUME' THEN 2 ELSE 1 END DESC"),self.params).mappings().first()
                if row is None:
                    raise NativePrimaryError('$.progress.terminal')
                record=self._open(row['body'],'result:'+row['phase'])
                if hashlib.sha256(canonical(record)).hexdigest()!=row['result_hash']:
                    raise NativePrimaryError('$.progress.integrity')
                record=self.check_execution(record,self.binding);status=record['result_envelope']['runtime_result']['status']
                if status!=value['runtime_status']or status=='WAITING_FOR_APPROVAL'or(state=='COMPLETED')!=(status=='COMPLETED'):
                    raise NativePrimaryError('$.progress.terminal')
            s.execute(text('INSERT INTO ae_native_primary_progress (tenant_id,execution_id,sequence,state,event_hash,body) VALUES (:tenant,:execution,:sequence,:state,:hash,:body)'),dict(self.params,sequence=seq,state=state,hash=hashlib.sha256(canonical(value)).hexdigest(),body=self._seal(value,'progress:'+str(seq))))
    def result(self,value):
        self.authorize();value=self.check_execution(value,self.binding);phase=value['phase'];state=self.worker_state(value);runtime=value['result_envelope']['runtime_result'];digest=hashlib.sha256(canonical(value)).hexdigest()
        with self.sessions()as s,s.begin():
            self._lock(s);latest=s.execute(text('SELECT max(sequence) FROM ae_native_primary_progress WHERE tenant_id=:tenant AND execution_id=:execution'),self.params).scalar_one()
            if latest!=3:
                raise NativePrimaryError('$.result.progress')
            prior=s.execute(text('SELECT result_hash FROM ae_native_primary_run WHERE tenant_id=:tenant AND execution_id=:execution AND phase=:phase'),dict(self.params,phase=phase)).one_or_none()
            if prior is not None:
                raise NativePrimaryError('$.result.duplicate')
            if phase=='RESUME':
                pending=s.execute(text("SELECT worker_state FROM ae_native_primary_run WHERE tenant_id=:tenant AND execution_id=:execution AND phase='SUSPEND'"),self.params).scalar_one_or_none()
                if pending!='WAITING':
                    raise NativePrimaryError('$.result.resume')
            s.execute(text('INSERT INTO ae_native_primary_run (tenant_id,execution_id,phase,runtime_status,worker_state,result_hash,body) VALUES (:tenant,:execution,:phase,:status,:state,:hash,:body)'),dict(self.params,phase=phase,status=runtime['status'],state=state,hash=digest,body=self._seal(value,'result:'+phase)))
        return dict(result_hash='sha256:'+digest,durable=True,durable_ref='AE:NATIVE_RESULT:'+self.binding['execution_id']+':'+phase)
    def load(self,phase):
        self.authorize()
        if phase not in ('READ','SUSPEND','RESUME'):
            raise NativePrimaryError('$.result.phase')
        with self.sessions()as s:
            self._lock(s);row=s.execute(text('SELECT result_hash,body,runtime_status,worker_state FROM ae_native_primary_run WHERE tenant_id=:tenant AND execution_id=:execution AND phase=:phase'),dict(self.params,phase=phase)).mappings().one_or_none()
            if row is None:
                return None
            value=self._open(row['body'],'result:'+phase)
            if hashlib.sha256(canonical(value)).hexdigest()!=row['result_hash']:
                raise NativePrimaryError('$.result.integrity')
            value=self.check_execution(value,self.binding)
            if self.worker_state(value)!=row['worker_state']or value['result_envelope']['runtime_result']['status']!=row['runtime_status']:
                raise NativePrimaryError('$.result.metadata')
            return value

    def start(self,claim,phase,now):
        """Fence a native phase once under its real AE job lease; never retry it."""
        self.authorize()
        if phase not in ('READ','SUSPEND','RESUME'):
            raise NativePrimaryError('$.attempt.phase')
        job,attempt=claim.job,claim.attempt
        if job['tenant_id']!=self.binding['tenant_id']or job['execution_id']!=self.binding['agent_execution_id']or job['executable_step_id']!=self.binding['executable_step_id']:
            raise NativePrimaryError('$.attempt.identity')
        if phase=='RESUME'and job['wait_id']!=self.wait_ref():
            raise NativePrimaryError('$.attempt.wait')
        with self.sessions()as s,s.begin():
            self._lock(s)
            active=s.execute(text("SELECT lease_token,lease_owner,lease_until,state FROM ae_runtime_job WHERE tenant_id=:tenant AND runtime_job_id=:job"),dict(self.params,job=job['runtime_job_id'])).mappings().one_or_none()
            if active is None or active['state']!='RUNNING'or active['lease_token']!=attempt['lease_token']or active['lease_owner']!=attempt['worker_id']or datetime.fromisoformat(str(active['lease_until']).replace('Z','+00:00'))<=datetime.fromisoformat(now.replace('Z','+00:00')):
                raise NativePrimaryError('$.attempt.lease')
            step=s.execute(text('SELECT state,version,step_contract_hash FROM ae_executable_step WHERE tenant_id=:tenant AND executable_step_id=:step'),dict(self.params,step=self.binding['executable_step_id'])).mappings().one_or_none()
            if step is None or step['state']!=('WAITING'if phase=='RESUME'else'READY')or step['step_contract_hash']!=self.binding['step_contract_hash']:
                raise NativePrimaryError('$.attempt.step')
            if phase=='RESUME':
                waiting=s.execute(text("SELECT worker_state FROM ae_native_primary_run WHERE tenant_id=:tenant AND execution_id=:execution AND phase='SUSPEND'"),self.params).scalar_one_or_none()
                if waiting!='WAITING':
                    raise NativePrimaryError('$.attempt.resume')
            exists=s.execute(text('SELECT 1 FROM ae_native_primary_attempt WHERE tenant_id=:tenant AND execution_id=:execution AND phase=:phase'),dict(self.params,phase=phase)).first()
            if exists:
                raise NativePrimaryError('$.attempt.already_started')
            s.execute(text('INSERT INTO ae_native_primary_attempt (tenant_id,execution_id,phase,runtime_job_id,lease_token,started_at) VALUES (:tenant,:execution,:phase,:job,:token,:now)'),dict(self.params,phase=phase,job=job['runtime_job_id'],token=attempt['lease_token'],now=now))
            changed=s.execute(text("UPDATE ae_executable_step SET state='RUNNING',version=version+1,updated_at=:now WHERE tenant_id=:tenant AND executable_step_id=:step AND version=:version AND state=:state"),dict(self.params,step=self.binding['executable_step_id'],version=step['version'],state=step['state'],now=now))
            if changed.rowcount!=1:
                raise NativePrimaryError('$.attempt.conflict')
            s.execute(text("UPDATE ae_agent_execution SET state='RUNNING',phase='STEP_EXECUTION',version=version+1,updated_at=:now WHERE tenant_id=:tenant AND agent_execution_id=:agent AND state IN ('RUNNING','WAITING_APPROVAL')"),dict(self.params,agent=self.binding['agent_execution_id'],now=now))

    def handoff(self,phase,now):
        """Persist genuine wait/reconciliation; terminal outcomes use AE's engine."""
        value=self.load(phase)
        if value is None:
            raise NativePrimaryError('$.handoff.result')
        state=self.worker_state(value)
        if state not in ('WAITING','RECONCILIATION_REQUIRED'):
            return state
        with self.sessions()as s,s.begin():
            self._lock(s)
            changed=s.execute(text('UPDATE ae_executable_step SET state=:state,version=version+1,updated_at=:now WHERE tenant_id=:tenant AND executable_step_id=:step AND state=\'RUNNING\''),dict(self.params,state=state,step=self.binding['executable_step_id'],now=now))
            if changed.rowcount!=1:
                raise NativePrimaryError('$.handoff.conflict')
            s.execute(text('UPDATE ae_agent_execution SET state=:state,phase=\'STEP_EXECUTION\',version=version+1,updated_at=:now WHERE tenant_id=:tenant AND agent_execution_id=:agent AND state=\'RUNNING\''),dict(self.params,state='WAITING_APPROVAL'if state=='WAITING'else state,agent=self.binding['agent_execution_id'],now=now))
        return state

    def wait_ref(self):
        value=self.load('SUSPEND')
        if value is None or self.worker_state(value)!='WAITING':
            raise NativePrimaryError('$.wait.result')
        info=value['result_envelope']['runtime_result']['suspension']
        return 'AE:NATIVE_WAIT:'+self.binding['execution_id']+':'+str(info['checkpoint_version'])+':'+info['approval_request_id']

    def terminal(self,claim,phase,started_at,completed_at):
        """Atomic native StepResult commit; consumes no Python approval wait."""
        value=self.load(phase)
        if value is None:
            raise NativePrimaryError('$.terminal.result')
        state=self.worker_state(value)
        if state not in ('SUCCEEDED','FAILED','BLOCKED','CANCELLED'):
            raise NativePrimaryError('$.terminal.state')
        result_ref='AE:NATIVE_RESULT:'+self.binding['execution_id']+':'+phase
        payload=dict(native_result_ref=result_ref,result_hash='sha256:'+hashlib.sha256(canonical(value)).hexdigest(),backend_profile=PROFILE,runtime_status=value['result_envelope']['runtime_result']['status'])
        with self.sessions()as s,s.begin():
            self._lock(s)
            active=s.execute(text('SELECT state,lease_token,lease_owner,lease_until FROM ae_runtime_job WHERE tenant_id=:tenant AND runtime_job_id=:job'),dict(self.params,job=claim.job['runtime_job_id'])).mappings().one_or_none()
            if active is None or active['state']!='RUNNING'or active['lease_token']!=claim.attempt['lease_token']or active['lease_owner']!=claim.attempt['worker_id']or datetime.fromisoformat(str(active['lease_until']).replace('Z','+00:00'))<=datetime.fromisoformat(completed_at.replace('Z','+00:00')):
                raise NativePrimaryError('$.terminal.lease')
            step=s.execute(text('SELECT * FROM ae_executable_step WHERE tenant_id=:tenant AND executable_step_id=:step'),dict(self.params,step=self.binding['executable_step_id'])).mappings().one_or_none()
            if step is None or step['state']!='RUNNING'or str(step['agent_execution_id'])!=self.binding['agent_execution_id']or str(step['executable_plan_id'])!=self.binding['executable_plan_id']or step['output_contract_ref']!='contract://nex/ae/native-primary-result/v1':
                raise NativePrimaryError('$.terminal.step')
            result=build_step_result(step_result_id=str(uuid4()),execution_id=self.binding['agent_execution_id'],executable_plan_id=self.binding['executable_plan_id'],executable_step_id=self.binding['executable_step_id'],compiled_step_key=step['compiled_step_key'],logical_step_ref=step['logical_step_id'],attempt_no=claim.attempt['attempt_no'],status=state,result_contract_ref=step['output_contract_ref'],result_payload=payload,started_at=started_at,completed_at=completed_at,executor_kind='LOCAL_SKILL',business_operation_id=self.binding['business_operation_id'],evidence_refs=(result_ref,),error_ref=None if state=='SUCCEEDED'else result_ref)
            result=persist_step_result_in_session(s,self.binding['tenant_id'],result)
            updated=s.execute(text("UPDATE ae_executable_step SET state=:state,result_ref=:ref,completed_at=:now,updated_at=:now,version=version+1 WHERE tenant_id=:tenant AND executable_step_id=:step AND state='RUNNING'AND version=:version"),dict(self.params,state=state,ref='AE:STEP_RESULT:'+result['step_result_id'],now=completed_at,step=self.binding['executable_step_id'],version=step['version']))
            if updated.rowcount!=1:
                raise NativePrimaryError('$.terminal.conflict')
            moved=s.execute(text("UPDATE ae_agent_execution SET phase='RESULT_VERIFY',version=version+1,updated_at=:now WHERE tenant_id=:tenant AND agent_execution_id=:agent AND state='RUNNING'AND phase='STEP_EXECUTION'"),dict(self.params,agent=self.binding['agent_execution_id'],now=completed_at))
            if moved.rowcount!=1:
                raise NativePrimaryError('$.terminal.execution')
        return result

    def observation(self,phase,report):
        """Separate observational evidence; never edits the Primary Result."""
        from nex_nsl_primary_validation import bounded
        self.authorize();bounded(report)
        if phase not in ('READ','SUSPEND','RESUME')or report.get('phase')!=phase or report.get('status')not in ('MATCH','ERROR'):
            raise NativePrimaryError('$.comparison.report')
        digest=hashlib.sha256(canonical(report)).hexdigest()
        with self.sessions()as s,s.begin():
            self._lock(s)
            if not s.execute(text('SELECT 1 FROM ae_native_primary_run WHERE tenant_id=:tenant AND execution_id=:execution AND phase=:phase'),dict(self.params,phase=phase)).first():
                raise NativePrimaryError('$.comparison.primary_result')
            row=s.execute(text('SELECT report_hash,body FROM ae_native_primary_comparison WHERE tenant_id=:tenant AND execution_id=:execution AND phase=:phase'),dict(self.params,phase=phase)).mappings().one_or_none()
            if row is not None:
                if row['report_hash']!=digest or self._open(row['body'],'comparison:'+phase)!=report:
                    raise NativePrimaryError('$.comparison.conflict')
            else:s.execute(text('INSERT INTO ae_native_primary_comparison(tenant_id,execution_id,phase,report_hash,body)VALUES(:tenant,:execution,:phase,:hash,:body)'),dict(self.params,phase=phase,hash=digest,body=self._seal(report,'comparison:'+phase)))
        return 'AE:NATIVE_COMPARISON:'+self.binding['execution_id']+':'+phase

    def delivery_fault(self,phase,path):
        """Retain a known native Result and a separate codeless delivery fault."""
        import re
        value=self.load(phase)
        if value is None:
            return None
        digest=hashlib.sha256(canonical(value)).hexdigest();state=self.worker_state(value)
        path=path if isinstance(path,str)and re.fullmatch(r'\$\.[a-zA-Z_][a-zA-Z0-9_.]{0,200}',path)else'$.native.delivery'
        report=dict(phase=phase,path=path,diagnostic_code=None,native_result_hash='sha256:'+digest,runtime_status=value['result_envelope']['runtime_result']['status'],automatic_write_retries=0)
        with self.sessions()as s,s.begin():
            self._lock(s)
            s.execute(text('INSERT INTO ae_native_primary_delivery_fault(tenant_id,execution_id,phase,result_hash,body)VALUES(:tenant,:execution,:phase,:hash,:body)ON CONFLICT(tenant_id,execution_id,phase)DO NOTHING'),dict(self.params,phase=phase,hash=digest,body=self._seal(report,'delivery-fault:'+phase)))
            row=s.execute(text('SELECT result_hash,body FROM ae_native_primary_delivery_fault WHERE tenant_id=:tenant AND execution_id=:execution AND phase=:phase'),dict(self.params,phase=phase)).mappings().one()
            if row['result_hash']!=digest or self._open(row['body'],'delivery-fault:'+phase)['native_result_hash']!='sha256:'+digest:
                raise NativePrimaryError('$.delivery.fault_conflict')
        return 'RECONCILIATION_REQUIRED'if state=='RECONCILIATION_REQUIRED'else'BLOCKED'
