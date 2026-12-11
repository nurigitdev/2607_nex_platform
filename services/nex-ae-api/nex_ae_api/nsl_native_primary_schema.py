"""Explicit AE-owned test schema admission; ordinary migrations are untouched."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re

from sqlalchemy import text, bindparam
from nex_nsl_primary_host import NativePrimaryError as NativeStateError

ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = ROOT / 'database/nex-ae-api/native-primary-test-migrations/0001_native_primary.sql'
SCHEMA_SHA256 = '0317e4c5dbf7fdf0ccc8929105d979eb69af52e3cbeecd859954c63bdc421a72'
VERSION = '0001_native_primary'
BASELINE = '2517_ae_product_preparation_resume'
TABLES = ('ae_native_nsl_checkpoint','ae_native_nsl_outcome','ae_native_nsl_test_schema','ae_native_primary_schema','ae_native_primary_binding','ae_native_primary_progress','ae_native_primary_run','ae_native_primary_snapshot','ae_native_primary_attempt','ae_native_primary_replay_snapshot','ae_native_primary_comparison','ae_native_primary_delivery','ae_native_primary_delivery_fault')


def install_native_primary_schema(engine, *, mode, expected_sha256, path=SCHEMA_PATH):
    """Install only into an explicitly owned disposable AE test namespace.

    The caller supplies an admission digest; both that digest and the SQL bytes
    must match the reviewed constant. No NSL Job flag can invoke this installer.
    A separate ledger binds this installation without extending schema_migrations.
    """
    if mode != 'DEV_TEST_RUST_PRIMARY' or expected_sha256 != SCHEMA_SHA256:
        raise NativeStateError('$.schema.admission')
    path = Path(path)
    if path.is_symlink() or path.is_junction() or not path.is_file() or not 0 < path.stat().st_size <= 65_536:
        raise NativeStateError('$.schema.file')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise NativeStateError('$.schema.hash')
    # Connection and transaction scopes are classes, retaining frozen errors.
    with engine.connect() as connection, connection.begin():
        database, role, schema = connection.execute(text('SELECT current_database(),current_user,current_schema()')).one()
        if database != 'nex_ae_test' or role != 'nex_ae_user' or re.fullmatch(r'r15_s01_[0-9a-f]{32}', schema or '') is None:
            raise NativeStateError('$.schema.environment')
        head = connection.execute(text('SELECT max(version) FROM schema_migrations')).scalar_one()
        if head != BASELINE:
            raise NativeStateError('$.schema.baseline')
        qualified = schema + '.ae_native_primary_schema'
        exists = connection.execute(text('SELECT to_regclass(:name)'), {'name': qualified}).scalar_one()
        installed = False
        if exists is not None:
            row = connection.execute(text('SELECT sql_sha256 FROM ae_native_primary_schema WHERE version=:version'), {'version': VERSION}).scalar_one_or_none()
            if row != expected_sha256:
                raise NativeStateError('$.schema.ledger')
        else:
            connection.exec_driver_sql(raw.decode('utf-8'))
            connection.execute(text('INSERT INTO ae_native_primary_schema(version,sql_sha256) VALUES (:version,:sha)'), {'version': VERSION, 'sha': expected_sha256})
            installed = True
        count = connection.execute(text('SELECT count(*) FROM pg_catalog.pg_tables WHERE schemaname=:schema AND tablename IN :tables').bindparams(bindparam('tables',expanding=True)), dict(schema=schema,tables=TABLES)).scalar_one()
        if count != len(TABLES):
            raise NativeStateError('$.schema.inventory')
    return dict(version=VERSION, sql_sha256=expected_sha256, installed=installed, ordinary_migration_head=BASELINE)
