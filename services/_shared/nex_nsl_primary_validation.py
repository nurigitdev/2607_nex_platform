"""Validate native boundary data outside AE's public NSL import boundary."""
from copy import deepcopy
from nsl.api import ProgressEvent,SkillExecutionJob
from nsl.audit import AuditEvent, value_hash
from nsl.core import DataClassification
from nsl.data_protection import ensure_no_credential_material
from nex_nsl_protected_write_ports import envelope
from nex_nsl_primary_host import NativePrimaryError
from nex_nsl_read_transport import canonical

STATES = {'CREATED','RUNNING','COMPLETED','FAILED','TOOL_ERROR','VALIDATION_ERROR','LIMIT_EXCEEDED','CANCELLED','WAITING_FOR_APPROVAL','RECONCILIATION_REQUIRED'}
BASE = {'schema_version','execution_id','skill_id','skill_version','semantic_hash','status','completeness','checks','outputs','resources','error'}
EXT = {'validation','pre_write_eligibility','approval','write','verification','suspension'}

def bounded(value):
    try:
        ensure_no_credential_material(value, 'native_primary')
        raw=canonical(value)
        if len(raw)>8_388_608:
            raise ValueError()
    except (ValueError,TypeError,RecursionError):raise NativePrimaryError('$.wire')from None

def validate_progress(value,binding):
    bounded(value)
    try:
        event=ProgressEvent.from_data(value).to_data()
        for key in ('execution_id','skill_id','skill_version'):
            if event[key]!=binding[key]:
                raise ValueError()
        return event
    except (ValueError,TypeError,KeyError):raise NativePrimaryError('$.progress.identity')from None

def validate_execution(value,binding):
    bounded(value)
    try:
        if set(value)!={'phase','result_envelope','evidence','audit_events'}or value['phase']not in ('READ','SUSPEND','RESUME'):
            raise ValueError()
        outer=value['result_envelope']
        if set(outer)!={'format','schema_version','runtime_result'}or outer['format']!='NEX-NSL-RUNTIME-RESULT'or outer['schema_version']!='1.0':
            raise ValueError()
        result=outer['runtime_result'];version=result['schema_version']
        if version not in ('1.0','1.1')or set(result)!=(BASE if version=='1.0'else BASE|EXT):
            raise ValueError()
        for key in ('execution_id','skill_id','skill_version','semantic_hash'):
            if result[key]!=binding[key]:
                raise ValueError()
        if result['status']not in STATES or result['completeness']not in ('COMPLETE','PARTIAL','UNKNOWN'):
            raise ValueError()
        resources=result['resources']
        if set(resources)!={'tool_calls','loop_iterations','emitted_rows','max_collection_size_seen'}or any(type(v)is not int or v<0 for v in resources.values()):
            raise ValueError()
        if not isinstance(result['checks'],list)or not isinstance(result['outputs'],list):
            raise ValueError()
        for row in result['outputs']:
            for field in row['fields']:
                env={k:v for k,v in field.items()if k!='name'}
                envelope(env)
        if not isinstance(value['audit_events'],list)or not value['audit_events']:
            raise ValueError()
        expected_payload=dict(phase=value['phase'],runtime_status=result['status'],result_hash='sha256:'+__import__('hashlib').sha256(canonical(outer)).hexdigest())
        previous=None
        for index,event in enumerate(value['audit_events'],1):
            checked=AuditEvent.from_data(event)
            for key in ('execution_id','skill_id','skill_version','semantic_hash'):
                if event[key]!=binding[key]:
                    raise ValueError()
            if event['tenant_id']!=binding['tenant_id']or event['sequence']!=index or event['previous_event_hash']!=previous:
                raise ValueError()
            if 'subject_id'in binding and event['subject_id']!=binding['subject_id']:
                raise ValueError()
            if event['event_type']!='NATIVE_EXECUTION_RESULT'or event['runtime_version']!='0.2.1':
                raise ValueError()
            if event['payload']not in (expected_payload,dict(redacted=True,value_hash=value_hash(expected_payload))):
                raise ValueError()
            previous=checked.event_hash
        return deepcopy(value)
    except (ValueError,TypeError,KeyError,AttributeError):raise NativePrimaryError('$.result.binding')from None

def validate_snapshot(value,binding):
    bounded(value)
    try:
        if set(value)!={'value','value_hash'}or value_hash(value['value'])!=value['value_hash']:
            raise ValueError()
        job=SkillExecutionJob.from_data(value['value']).to_data()
        for key in ('execution_id','skill_id','skill_version'):
            if job[key]!=binding[key]:
                raise ValueError()
        if job['expected_semantic_hash']!=binding['semantic_hash']or job['principal']['tenant_id']!=binding['tenant_id']:
            raise ValueError()
        if 'subject_id'in binding and job['principal']['subject_id']!=binding['subject_id']:
            raise ValueError()
        return deepcopy(value)
    except (ValueError,TypeError,KeyError,AttributeError):raise NativePrimaryError('$.snapshot.binding')from None


def worker_state(execution):
    status=execution['result_envelope']['runtime_result']['status']
    states={'COMPLETED':'SUCCEEDED','WAITING_FOR_APPROVAL':'WAITING','RECONCILIATION_REQUIRED':'RECONCILIATION_REQUIRED','FAILED':'FAILED','TOOL_ERROR':'FAILED','VALIDATION_ERROR':'BLOCKED','LIMIT_EXCEEDED':'FAILED','CANCELLED':'CANCELLED'}
    if status not in states:
        raise NativePrimaryError('$.result.status')
    return states[status]


def delivery_progress(execution,binding):
    """Derive the missing terminal event from the exact validated native Result."""
    value=validate_execution(execution,binding);r=value['result_envelope']['runtime_result']
    if r['status']=='WAITING_FOR_APPROVAL':
        return None
    from nsl.api import ProgressState
    return ProgressEvent(execution_id=binding['execution_id'],sequence=4,state=ProgressState.COMPLETED if r['status']=='COMPLETED'else ProgressState.FAILED,skill_id=binding['skill_id'],skill_version=binding['skill_version'],runtime_status=r['status'],error_code=None if r['error']is None else r['error']['code']).to_data()


def delivery_evidence(execution,binding):
    """Link an actual WRITE result to its immutable request/outcome receipts."""
    value=validate_execution(execution,binding);r=value['result_envelope']['runtime_result'];e=value['evidence']
    if not isinstance(e,dict)or e.get('outcome')is None:
        if r.get('write')is not None:
            raise NativePrimaryError('$.delivery.outcome_missing')
        return None
    try:
        from nex_nsl_primary_shadow import domain
        outcome=e['outcome'];domain('COMMIT_OUTCOME',outcome);identity=outcome['identity'];summary=r['write']
        if identity['tenant_id']!=binding['tenant_id']or identity['business_operation_id']!=binding['business_operation_id']:
            raise ValueError()
        for source,target in (('tool_id','tool_id'),('node_id','node_id'),('idempotency_key','idempotency_key'),('payload_hash','payload_hash')):
            if summary[source]!=identity[target]:
                raise ValueError()
        if summary['commit_state']!=outcome['commit_state']or summary['business_reference']!=outcome['business_reference']:
            raise ValueError()
        if e.get('verification')is not None:
            verified=e['verification'];domain('VERIFICATION_OUTCOME',verified)
            if verified['identity']!=identity or verified['business_reference']!=outcome['business_reference']or r['verification']['status']!=verified['status']:
                raise ValueError()
        elif outcome['commit_state']=='COMMITTED':
            raise ValueError()
        flat={k:v for k,v in outcome.items()if k!='identity'}|identity
        h='sha256:'+__import__('hashlib').sha256(b'NSL-WRITE-OUTCOME-V1\0'+canonical(flat)).hexdigest()
        return dict(identity=identity,requested_record_hash=outcome['requested_record_hash'],record_hash=h,body=outcome)
    except (ValueError,TypeError,KeyError,AttributeError):raise NativePrimaryError('$.delivery.outcome_binding')from None
