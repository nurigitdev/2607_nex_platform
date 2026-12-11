"""AE-owned authenticated Snapshot storage for the admitted dev/test host."""
from copy import deepcopy
from datetime import UTC,datetime,timedelta
from uuid import uuid4
from hashlib import sha256
from sqlalchemy import text
from nex_nsl_read_transport import canonical
from nex_nsl_primary_host import NativePrimaryError


class NativeReplaySnapshots:
    def __init__(self,store,*,data_policy,current_principal,validate_put,validate_record,authorize_read,clock=lambda:datetime.now(UTC),max_snapshots=10000):
        if not callable(current_principal)or type(max_snapshots)is not int or not 1<=max_snapshots<=10000:
            raise NativePrimaryError('$.snapshot.configuration')
        self.store=store;self.policy=deepcopy(data_policy);self.current=current_principal;self.check_put=validate_put;self.check_record=validate_record;self.check_read=authorize_read;self.clock=clock;self.maximum=max_snapshots
    def put(self,value):
        self.store.authorize();request=self.check_put(value,self.store.binding,self.policy)
        stamp=self.clock()
        if stamp.tzinfo is None:
            raise NativePrimaryError('$.snapshot.clock')
        try:expires=stamp+timedelta(days=request['retention_days'])
        except (OverflowError,TypeError):raise NativePrimaryError('$.snapshot.retention')from None
        reference=dict(snapshot_id='native-snapshot-'+uuid4().hex,tenant_id=self.store.binding['tenant_id'],classification=request['classification'],value_hash=request['value_hash'],expires_at=expires.astimezone(UTC).isoformat())
        record=self.check_record(dict(reference=reference,request=request),self.store.binding,self.policy);raw=canonical(record)
        with self.store.sessions()as s,s.begin():
            self.store._lock(s)
            count=s.execute(text('SELECT count(*) FROM ae_native_primary_replay_snapshot WHERE tenant_id=:tenant AND execution_id=:execution'),self.store.params).scalar_one()
            if count>=self.maximum:
                raise NativePrimaryError('$.snapshot.count')
            s.execute(text('INSERT INTO ae_native_primary_replay_snapshot(tenant_id,execution_id,snapshot_id,expires_at,record_hash,body)VALUES(:tenant,:execution,:id,:expires,:hash,:body)'),dict(self.store.params,id=reference['snapshot_id'],expires=reference['expires_at'],hash=sha256(raw).hexdigest(),body=self.store._seal(record,'replay-snapshot:'+reference['snapshot_id'])))
        return reference
    def get(self,value):
        # Current authority is checked before selecting/decrypting a value.
        self.store.authorize();self.check_read(self.current(),self.store.binding)
        if not isinstance(value,dict)or set(value)!={'tenant_id','reference'}or value['tenant_id']!=self.store.binding['tenant_id']:
            raise NativePrimaryError('$.snapshot.tenant')
        r=value['reference']
        if not isinstance(r,dict)or not isinstance(r.get('snapshot_id'),str)or r.get('tenant_id')!=self.store.binding['tenant_id']:
            raise NativePrimaryError('$.snapshot.reference')
        with self.store.sessions()as s:
            self.store._lock(s)
            row=s.execute(text('SELECT expires_at,record_hash,body FROM ae_native_primary_replay_snapshot WHERE tenant_id=:tenant AND execution_id=:execution AND snapshot_id=:id'),dict(self.store.params,id=r['snapshot_id'])).mappings().one_or_none()
            if row is None:
                raise NativePrimaryError('$.snapshot.not_found')
            expires=datetime.fromisoformat(str(row['expires_at']).replace('Z','+00:00'))
            if self.clock()>=expires:
                raise NativePrimaryError('$.snapshot.expired')
            record=self.store._open(row['body'],'replay-snapshot:'+r['snapshot_id'])
            if sha256(canonical(record)).hexdigest()!=row['record_hash']:
                raise NativePrimaryError('$.snapshot.integrity')
            record=self.check_record(record,self.store.binding,self.policy)
            if record['reference']!=r or datetime.fromisoformat(r['expires_at'])!=expires:
                raise NativePrimaryError('$.snapshot.reference')
            q=record['request']
            return dict(reference=r,value=q['value'],hash_material=q['hash_material'],integrity_hash=q['integrity_hash'])
