"""Concrete Core Snapshot validation, outside AE's public-API import boundary."""
from copy import deepcopy
from nsl.audit import value_hash
from nsl.core import DataClassification,classification_allows,decode_value
from nsl.security import ExecutionPrincipal,PrincipalVerification
from nex_nsl_primary_validation import bounded
from nex_nsl_primary_host import NativePrimaryError


def snapshot_hash(value):
    if not isinstance(value,dict)or set(value)!={'kind','value'}or value['kind']not in ('NSL','ENCODED'):
        raise NativePrimaryError('$.snapshot.value')
    return value_hash(decode_value(value['value'])if value['kind']=='NSL'else value['value'])


def validate_put(value,binding,policy):
    bounded(value)
    try:
        if set(value)!={'tenant_id','classification','retention_days','value','hash_material','value_hash','integrity_hash'}or value['tenant_id']!=binding['tenant_id']:
            raise ValueError()
        classification=DataClassification(value['classification'])
        # max_trace_classification controls trace disclosure, not whether an
        # encrypted Snapshot may retain its original Core classification.
        DataClassification(policy['max_trace_classification'])
        days=value['retention_days']
        if type(days)is not int or not 1<=days<=policy['snapshot_retention_days']:
            raise ValueError()
        if value['value_hash']!=snapshot_hash(value['hash_material'])or value['integrity_hash']!=snapshot_hash(value['value']):
            raise ValueError()
        return deepcopy(value)
    except (ValueError,TypeError,KeyError,OverflowError,RecursionError):raise NativePrimaryError('$.snapshot.put')from None


def authorize_read(principal,binding):
    bounded(principal)
    try:
        expected={'tenant_id','subject_id','actor_type','roles','scopes','auth_context_ref','verification','on_behalf_of'}
        if not isinstance(principal,dict)or set(principal)!=expected:
            raise ValueError()
        p=ExecutionPrincipal(tenant_id=principal['tenant_id'],subject_id=principal['subject_id'],actor_type=principal['actor_type'],roles=frozenset(principal['roles']),scopes=frozenset(principal['scopes']),auth_context_ref=principal['auth_context_ref'],verification=PrincipalVerification(principal['verification']),on_behalf_of=principal['on_behalf_of'])
        p.validate(require_verified=True)
        if p.tenant_id!=binding['tenant_id']or p.subject_id!=binding['subject_id']:
            raise ValueError()
        if 'nsl:replay:read'not in p.scopes:
            raise ValueError()
    except Exception:raise NativePrimaryError('$.snapshot.principal')from None


def validate_record(record,binding,policy):
    if not isinstance(record,dict)or set(record)!={'reference','request'}:
        raise NativePrimaryError('$.snapshot.record')
    request=validate_put(record['request'],binding,policy);r=record['reference']
    if set(r)!={'snapshot_id','tenant_id','classification','value_hash','expires_at'}or r['tenant_id']!=binding['tenant_id']or r['classification']!=request['classification']or r['value_hash']!=request['value_hash']:
        raise NativePrimaryError('$.snapshot.reference')
    return deepcopy(record)
