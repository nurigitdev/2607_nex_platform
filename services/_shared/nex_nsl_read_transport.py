# Vendored unchanged R12-S05 OS adapter from frozen NSL 8352c9e; R14-S02 owns its use.
"""R12-S05 acceptance-only Python OS adapter (stdlib, one child, no retries).

A single monotonic timeout covers input drain, bounded stdout/stderr and child
exit. Cleanup has a separate budget. Raw child errors never enter observations.
This harness does not infer WRITE commit state from transport outcomes.
"""
from __future__ import annotations
import asyncio
from dataclasses import dataclass
import json
from math import isfinite

MAX_BYTES=8_388_608
MAX_STDERR=65_536

@dataclass(frozen=True)
class Observation:
    kind: str
    result: bytes|None=None
    cleanup_failed: bool=False
    attempts: int=1

class LimitError(Exception):pass

def canonical(v):
    return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')

def strict_json(raw):
    if len(raw)>MAX_BYTES:raise ValueError('limit')
    def pairs(items):
        d={}
        for k,v in items:
            if k in d:raise ValueError('duplicate')
            d[k]=v
        return d
    def reject(_):raise ValueError('number')
    d=json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,parse_float=reject,parse_constant=reject)
    stack=[(d,0)];nodes=0
    while stack:
        v,depth=stack.pop();nodes+=1
        if depth>128 or nodes>100_000:raise ValueError('tree limit')
        if isinstance(v,dict):stack.extend((x,depth+1)for x in v.values())
        elif isinstance(v,list):stack.extend((x,depth+1)for x in v)
    if canonical(d)!=raw:raise ValueError('canonical')
    return d

def decode_result(raw,job,credential_screen):
    """Decode/correlate detached JSON, not a new public Result model decoder.

    The gate additionally compares every byte with the frozen Oracle envelope.
    """
    d=strict_json(raw)
    if not isinstance(d,dict)or set(d)!={'format','schema_version','runtime_result'}or d['format']!='NEX-NSL-RUNTIME-RESULT'or d['schema_version']!='1.0':raise ValueError('envelope')
    r=d['runtime_result']
    if not isinstance(r,dict):raise ValueError('result')
    fields={'schema_version','execution_id','skill_id','skill_version','semantic_hash','status','completeness','checks','outputs','resources','error'}
    optional={'validation','pre_write_eligibility','approval','write','verification','suspension'}
    if fields-set(r)or set(r)-fields-optional or r['schema_version']not in ('1.0','1.1'):raise ValueError('fields')
    for key,target in (('execution_id','execution_id'),('skill_id','skill_id'),('skill_version','skill_version'),('semantic_hash','expected_semantic_hash')):
        if r[key]!=job[target]:raise ValueError('binding')
    if r['status']not in ('CREATED','RUNNING','COMPLETED','FAILED','TOOL_ERROR','VALIDATION_ERROR','LIMIT_EXCEEDED','CANCELLED','WAITING_FOR_APPROVAL','RECONCILIATION_REQUIRED'):raise ValueError('status')
    if r['completeness']not in ('COMPLETE','PARTIAL','UNKNOWN')or not isinstance(r['checks'],list)or not isinstance(r['outputs'],list)or not isinstance(r['resources'],dict):raise ValueError('shape')
    credential_screen(d)
    return d

async def run_child(argv,job,timeout=20.0,cleanup_timeout=3.0,*,stdout_limit=MAX_BYTES,stderr_limit=MAX_STDERR):
    if len(job)>MAX_BYTES or not isfinite(timeout)or timeout<=0 or not isfinite(cleanup_timeout)or cleanup_timeout<=0 or not 0<=stdout_limit<=MAX_BYTES or not 0<=stderr_limit<=MAX_STDERR:return Observation('INVALID_INPUT',attempts=0)
    p=None;tasks=[];kind='SPAWN_FAILED';result=None;cleanup_failed=False
    # Start the deadline before spawn; no phase receives a fresh execution budget.
    loop=asyncio.get_running_loop();end=loop.time()+timeout
    async def read(stream,limit):
        data=bytearray()
        while True:
            part=await stream.read(min(65_536,limit+1-len(data)))
            if not part:return bytes(data)
            data.extend(part)
            if len(data)>limit:raise LimitError
    async def write():
        try:
            p.stdin.write(job);await p.stdin.drain();p.stdin.close();await p.stdin.wait_closed()
            return True
        except (BrokenPipeError,ConnectionResetError):
            # An early target failure may close stdin before reading the Job.
            # Still collect its bounded frame and exit under the same deadline.
            return False
    try:
        p=await asyncio.wait_for(asyncio.create_subprocess_exec(*argv,stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE),max(0,end-loop.time()))
        tasks=[asyncio.create_task(write()),asyncio.create_task(read(p.stdout,stdout_limit)),asyncio.create_task(read(p.stderr,stderr_limit)),asyncio.create_task(p.wait())]
        sent,out,err,code=await asyncio.wait_for(asyncio.gather(*tasks),max(0,end-loop.time()))
        if loop.time()>=end:kind='TIMED_OUT'
        elif code!=0:kind='CHILD_FAILED'
        elif not sent:kind='IO_ERROR'
        elif err:kind='PROTOCOL_ERROR'
        else:kind='RECEIVED';result=out
    except asyncio.TimeoutError:kind='TIMED_OUT'
    except LimitError:kind='OUTPUT_LIMIT'
    except (BrokenPipeError,ConnectionError,OSError):kind='IO_ERROR' if p is not None else 'SPAWN_FAILED'
    finally:
        # Killing and reaping direct child is independent from the execution budget.
        # No result survives timeout, cleanup failure or a nonzero child exit.
        for t in tasks:
            if not t.done():t.cancel()
        if p is not None:
            try:
                if p.returncode is None:p.kill()
                await asyncio.wait_for(asyncio.gather(p.wait(),*tasks,return_exceptions=True),cleanup_timeout)
            except (OSError,asyncio.TimeoutError):cleanup_failed=True
    if cleanup_failed:return Observation(kind,None,True)
    return Observation(kind,result if kind=='RECEIVED'else None)

async def run_bridge(argv,job,credential_screen,**kwargs):
    """Acceptance bridge: a rejected frame never publishes raw child bytes."""
    try:identity=strict_json(job)
    except (ValueError,RecursionError):return Observation('INVALID_INPUT',attempts=0)
    observed=await run_child(argv,job,**kwargs)
    if observed.kind!='RECEIVED'or observed.cleanup_failed:return observed
    try:decode_result(observed.result,identity,credential_screen)
    except (ValueError,KeyError,TypeError,RecursionError):return Observation('PROTOCOL_ERROR')
    return observed
