"""Explicit native compiler composition; source bodies stay process-local."""
from __future__ import annotations
from nex_nsl_primary_host import execute_primary,NativePrimaryError

DEFAULT_LIMITS=dict(max_nesting=16,max_bytes=8_388_608,max_depth=128,max_nodes=100_000,max_include_depth=16,max_include_files=100,max_source_bytes=10_485_760)

async def compile_native(*,environment,source_id,logical_path,source,includes,catalog,limits,executable,expected_binary_sha256):
    # No provider, approval or storage port exists in the compilation action.
    def no_port(*_):raise NativePrimaryError('$.compile.unexpected_port')
    document=dict(format='NEX-NSL-DEV-TEST-COMPILE',schema_version='1.0',source_id=source_id,logical_path=logical_path,source=source,includes=includes,catalog=catalog,limits=limits)
    out=await execute_primary(environment=environment,document=document,executable=executable,expected_binary_sha256=expected_binary_sha256,dispatch=no_port)
    if out['transport']!='OK' or out['cleanup_failed'] or out['result']['status']!='EXECUTED':
        raise NativePrimaryError('$.compile.transport')
    value=out['result']['execution']
    if not isinstance(value,dict) or type(value.get('compiled'))is not bool:
        raise NativePrimaryError('$.compile.result')
    return value
