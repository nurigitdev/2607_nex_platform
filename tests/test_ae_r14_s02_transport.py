# Reviewed process boundary tests ported from frozen NSL 8352c9e.
"""Real OS pipe/process boundaries and safe decode failures, without pytest."""
import asyncio,json,sys,tempfile,unittest
from pathlib import Path
from nex_nsl_read_transport import *
class BridgeHarnessTests(unittest.TestCase):
    def child(self,code,data=b'',**kwargs):
        return asyncio.run(run_child([sys.executable,'-I','-B','-c',code],data,**kwargs))
    def test_bounded_stdout_and_stderr_inclusive_edges(self):
        for limit in (0,1,15,16):
            for size in sorted({0,max(0,limit-1),limit,limit+1}):
                for stream in ('stdout','stderr'):
                    o=self.child(f'import sys;sys.stdin.buffer.read();sys.{stream}.buffer.write(b"x"*{size})',**{stream+'_limit':limit})
                    self.assertEqual(o.kind,'OUTPUT_LIMIT'if size>limit else'PROTOCOL_ERROR'if stream=='stderr'and size else'RECEIVED')
                    if size>limit:self.assertIsNone(o.result)
    def test_eight_mib_input_output_edges(self):
        for size in (MAX_BYTES-1,MAX_BYTES):
            o=self.child('import sys;d=sys.stdin.buffer.read();sys.stdout.buffer.write(d)',b'x'*size)
            self.assertEqual((o.kind,len(o.result)),('RECEIVED',size))
        self.assertEqual(self.child('',b'x'*(MAX_BYTES+1)).kind,'INVALID_INPUT')
        self.assertEqual(self.child(f'import sys;sys.stdout.buffer.write(b"x"*{MAX_BYTES+1})').kind,'OUTPUT_LIMIT')
    def test_timeout_includes_input_and_child_exit_and_never_exposes_early_result(self):
        for code,data in [('import time;time.sleep(30)',b'x'*MAX_BYTES),('import sys,time;sys.stdin.buffer.read();sys.stdout.buffer.write(b"{}");sys.stdout.buffer.flush();time.sleep(30)',b'')]:
            o=self.child(code,data,timeout=0.4)
            self.assertEqual((o.kind,o.result,o.attempts),('TIMED_OUT',None,1));self.assertFalse(o.cleanup_failed)
    def test_crash_stderr_and_spawn_errors_are_safe(self):
        for code,kind in [('import sys;sys.stderr.write("SYNTHETIC_PRIVATE_DETAIL");sys.exit(4)','CHILD_FAILED'),('import sys;sys.stderr.write("private")','PROTOCOL_ERROR')]:
            o=self.child(code);self.assertEqual(o.kind,kind);self.assertIsNone(o.result);self.assertNotIn('private',repr(o))
        o=asyncio.run(run_child(['/nonexistent/nsl-synthetic-child'],b''));self.assertEqual(o.kind,'SPAWN_FAILED')
    def test_invalid_deadlines_and_limits_never_spawn(self):
        for kw in ({'timeout':0},{'timeout':float('nan')},{'cleanup_timeout':-1},{'stdout_limit':MAX_BYTES+1},{'stderr_limit':-1}):
            self.assertEqual(self.child('',**kw).attempts,0)
    def test_canonical_json_rejects_duplicate_float_unicode_and_depth(self):
        for raw in (b'{"x":1,"x":2}',b'1.0',b'NaN',b'{}\n',b'\xff',b'['*130+b'0'+b']'*130):
            with self.assertRaises(ValueError):strict_json(raw)
        self.assertEqual(strict_json(canonical({'한글':[True,1]})),{'한글':[True,1]})
    def test_decode_rejects_binding_credentials_unknown_fields_and_bad_frames(self):
        f=Path(__file__).resolve().parents[1]/'native/nsl-read-shadow-host/tests/fixture.json'
        row=json.loads(f.read_bytes());raw=bytes.fromhex(row['expected_result_hex']);job=row['job']
        d=decode_result(raw,job,lambda _:None);self.assertEqual(d['runtime_result']['status'],'COMPLETED')
        for mutation in ('binding','unknown','format','shape','status'):
            x=json.loads(raw)
            if mutation=='binding':x['runtime_result']['execution_id']='other'
            elif mutation=='unknown':x['runtime_result']['extra']=True
            elif mutation=='format':x['format']='other'
            elif mutation=='shape':x['runtime_result']['outputs']={}
            else:x['runtime_result']['status']='OTHER'
            with self.assertRaises(ValueError):decode_result(canonical(x),job,lambda _:None)
        def refuse(_):raise ValueError('safe credentials refusal')
        with self.assertRaises(ValueError):decode_result(raw,job,refuse)
    def test_actual_child_protocol_and_cleanup_errors_do_not_publish(self):
        job=canonical({})
        for output in ('{}','invalid','{"format":"bad"}'):
            code='import sys;sys.stdin.buffer.read();sys.stdout.write('+repr(output)+')'
            o=asyncio.run(run_bridge([sys.executable,'-I','-B','-c',code],job,lambda _:None))
            self.assertEqual((o.kind,o.result),('PROTOCOL_ERROR',None))
        from unittest.mock import patch
        class BrokenInput:
            def write(self,_):raise OSError('private input failure')
        class Empty:
            async def read(self,_):return b''
        class Child:
            returncode=None;stdin=BrokenInput();stdout=Empty();stderr=Empty()
            def kill(self):raise OSError('private cleanup detail')
            async def wait(self):await asyncio.sleep(30)
        async def spawn(*args,**kwargs):return Child()
        async def check():
            with patch('asyncio.create_subprocess_exec',spawn):return await run_child(['mock'],b'{}')
        o=asyncio.run(check());self.assertEqual((o.kind,o.result,o.cleanup_failed),('IO_ERROR',None,True));self.assertNotIn('private',repr(o))
    def test_early_nonzero_exit_preserves_target_failure_when_input_pipe_closes(self):
        o=self.child('import sys;sys.exit(7)',b'x'*MAX_BYTES)
        self.assertEqual((o.kind,o.result,o.cleanup_failed),('CHILD_FAILED',None,False))
    def test_real_core_screen_accepts_oracle_and_rejects_credentials(self):
        from nsl.data_protection import ensure_no_credential_material as screen
        ensure_no_credential_material=lambda data:screen(data,"$.read_shadow_result")
        f=Path(__file__).resolve().parents[1]/'native/nsl-read-shadow-host/tests/fixture.json'
        row=json.loads(f.read_bytes());raw=bytes.fromhex(row['expected_result_hex']);job=row['job']
        self.assertEqual(decode_result(raw,job,ensure_no_credential_material)['runtime_result']['status'],'COMPLETED')
        d=json.loads(raw);d['runtime_result']['error']={'message':'Bearer SYNTHETIC_TEST_ONLY_TOKEN_0123456789'}
        with self.assertRaises(ValueError):decode_result(canonical(d),job,ensure_no_credential_material)

def test_invalid_job_and_non_object_runtime_are_rejected_without_launch():
    import pytest
    with pytest.raises(ValueError):strict_json(b' '* (MAX_BYTES+1))
    row=json.loads((Path(__file__).resolve().parents[1]/'native/nsl-read-shadow-host/tests/fixture.json').read_bytes())
    d=json.loads(bytes.fromhex(row['expected_result_hex']));d['runtime_result']=[]
    with pytest.raises(ValueError):decode_result(canonical(d),row['job'],lambda _:None)
    assert asyncio.run(run_bridge(['/must-not-spawn'],b'not json',lambda _:None)).attempts==0
    assert asyncio.run(run_bridge(['/must-not-spawn'],b'{}',lambda _:None)).kind=='SPAWN_FAILED'


def test_drain_failure_with_successful_exit_is_not_a_received_result():
    from unittest.mock import patch
    class BrokenInput:
        def write(self,_):raise BrokenPipeError()
    class Empty:
        async def read(self,_):return b''
    class Child:
        returncode=0;stdin=BrokenInput();stdout=Empty();stderr=Empty()
        async def wait(self):return 0
    async def spawn(*a,**kw):return Child()
    async def check():
        with patch('asyncio.create_subprocess_exec',spawn):return await run_child(['test'],b'{}')
    assert asyncio.run(check()).kind=='IO_ERROR'
