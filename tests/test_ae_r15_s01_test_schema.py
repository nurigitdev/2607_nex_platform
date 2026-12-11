"""Installer admission units; protected_write exercises actual PostgreSQL DDL."""
from pathlib import Path
import os
import pytest
from nex_nsl_primary_host import NativePrimaryError as NativeStateError
from nex_ae_api.nsl_native_primary_schema import install_native_primary_schema,SCHEMA_PATH,SCHEMA_SHA256,BASELINE

class Result:
    def __init__(self,value):self.value=value
    def one(self):return self.value
    def scalar_one(self):return self.value
    def scalar_one_or_none(self):return self.value

class Engine:
    def __init__(self):
        self.identity=('nex_ae_test','nex_ae_user','r15_s01_'+'a'*32);self.head=BASELINE;self.ledger=None;self.sha=SCHEMA_SHA256;self.count=13;self.opens=0;self.ddl=[];self.transactions=[]
    def connect(self):self.opens+=1;return self
    def begin(self):return self
    def __enter__(self):return self
    def __exit__(self,*exc):self.transactions.append(exc[0])
    def execute(self,query,params=None):
        sql=str(query)
        if 'current_database' in sql:return Result(self.identity)
        if 'max(version)' in sql:return Result(self.head)
        if 'to_regclass' in sql:return Result(self.ledger)
        if sql.startswith('SELECT sql_sha256'):return Result(self.sha)
        if 'count(*)' in sql:return Result(self.count)
        assert sql.startswith('INSERT INTO ae_native_primary_schema')
        assert params['sha']==SCHEMA_SHA256;return Result(None)
    def exec_driver_sql(self,raw):
        assert 'INSERT INTO schema_migrations'not in raw
        self.ddl.append(raw)

def install(engine,**kw):return install_native_primary_schema(engine,mode=kw.pop('mode','DEV_TEST_RUST_PRIMARY'),expected_sha256=kw.pop('expected_sha256',SCHEMA_SHA256),**kw)

def test_explicit_test_only_install_has_separate_ledger_and_is_idempotent():
    e=Engine();r=install(e);assert r['installed']and r['ordinary_migration_head']==BASELINE and len(e.ddl)==1
    e.ledger='owned-ledger';r=install(e);assert not r['installed']and len(e.ddl)==1

@pytest.mark.parametrize('field,value',[('mode','PRODUCTION'),('mode',None),('expected_sha256',''),('expected_sha256','0'*64)])
def test_invalid_admission_never_opens_database(field,value):
    e=Engine()
    with pytest.raises(NativeStateError,match='admission'):install(e,**{field:value})
    assert e.opens==0

@pytest.mark.parametrize('size',[0,1,65_535,65_536,65_537])
def test_file_byte_boundaries_fail_before_database(tmp_path,size):
    p=tmp_path/'schema.sql';p.write_bytes(b'x'*size);e=Engine()
    with pytest.raises(NativeStateError):install(e,path=p)
    assert e.opens==0

def test_non_file_missing_link_and_hash_drift_are_rejected(tmp_path):
    e=Engine()
    for p in (tmp_path,tmp_path/'missing'):
        with pytest.raises(NativeStateError,match='file'):install(e,path=p)
    if os.name!='nt':
        p=tmp_path/'link';p.symlink_to(SCHEMA_PATH)
        with pytest.raises(NativeStateError,match='file'):install(e,path=p)
    p=tmp_path/'schema.sql';p.write_bytes(SCHEMA_PATH.read_bytes()+b'\n')
    with pytest.raises(NativeStateError,match='hash'):install(e,path=p)
    assert not e.opens

@pytest.mark.parametrize('identity',[('other','nex_ae_user','r15_s01_'+'a'*32),('nex_ae_test','postgres','r15_s01_'+'a'*32),('nex_ae_test','nex_ae_user','public'),('nex_ae_test','nex_ae_user',None),('nex_ae_test','nex_ae_user','r15_s01_'+'a'*31),('nex_ae_test','nex_ae_user','r15_s01_'+'a'*33)])
def test_ordinary_database_role_and_schema_are_never_modified(identity):
    e=Engine();e.identity=identity
    with pytest.raises(NativeStateError,match='environment'):install(e)
    assert not e.ddl and NativeStateError in e.transactions

@pytest.mark.parametrize('head',['2516','2518_ae_native_controlled_state',None])
def test_unreviewed_baseline_is_rejected(head):
    e=Engine();e.head=head
    with pytest.raises(NativeStateError,match='baseline'):install(e)
    assert not e.ddl

@pytest.mark.parametrize('sha',[None,'0'*64])
def test_existing_installation_cannot_be_rebound(sha):
    e=Engine();e.ledger='owned-ledger';e.sha=sha
    with pytest.raises(NativeStateError,match='ledger'):install(e)
    assert not e.ddl

def test_missing_owned_tables_rolls_back_installation():
    e=Engine();e.count=3
    with pytest.raises(NativeStateError,match='inventory'):install(e)
    assert NativeStateError in e.transactions
