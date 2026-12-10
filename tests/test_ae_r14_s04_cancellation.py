import asyncio,threading
from types import SimpleNamespace
import pytest
from nex_nsl_protected_write_ports import NativeProtectedPorts,instant,envelope
from nex_nsl_protected_write_host import ProtectedWriteHostError

@pytest.mark.parametrize('mode',['suppressed','cleanup_error','cancelled','timeout','connection','exception','normal'])
def test_provider_cancellation_waits_for_cleanup_and_retains_final_result(mode):
    async def run():
        started=asyncio.Event();cleaned=[];cancel=threading.Event();sentinel=object()
        async def execute(_):
            started.set()
            if mode=='normal':return sentinel
            if mode=='timeout':raise TimeoutError()
            if mode=='connection':raise ConnectionError()
            if mode=='exception':raise ValueError('protected provider internals')
            try:await asyncio.Event().wait()
            except asyncio.CancelledError:
                await asyncio.sleep(.001);cleaned.append(True)
                if mode=='suppressed':return sentinel
                if mode=='cleanup_error':raise RuntimeError('protected cleanup detail')
                raise
        ports=object.__new__(NativeProtectedPorts);ports.provider=SimpleNamespace(execute=execute);ports.provider_errors=[]
        task=asyncio.create_task(ports._execute_provider(None,cancel));await started.wait();cancel.set()
        if mode in ('normal','suppressed'):assert await task is sentinel
        else:
            with pytest.raises(ProtectedWriteHostError)as error:await task
            assert 'protected'not in str(error.value)or str(error.value).endswith('protected WRITE host failed')
            assert ports.provider_errors
        assert bool(cleaned)==(mode in ('suppressed','cleanup_error','cancelled'))
    asyncio.run(run())

def test_codec_rejects_naive_time_and_non_envelope_shape():
    with pytest.raises(ProtectedWriteHostError):instant('2026-12-10T00:00:00')
    with pytest.raises(ProtectedWriteHostError):envelope({})
