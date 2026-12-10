"""Post-execution WRITE observation: Primary returns unchanged; no live Shadow ports."""
from __future__ import annotations
import asyncio
from copy import deepcopy
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
import secrets
import tempfile

import nex_nsl_read_transport as transport
from nex_nsl_write_observation import PrimaryWriteRecorder, WriteShadowError, detached, digest


@dataclass(frozen=True)
class WriteShadowOutcome:
    primary_value: object
    comparison: dict


def input_frame(recorder,job,*,business_operation_id,artifact,package,catalog_document,verification_keys,trust_profile):
    from nsl.api import SkillExecutionJob
    if recorder.failure_path: raise WriteShadowError(recorder.failure_path)
    data=SkillExecutionJob.from_data(job).to_data()
    if type(package) is not bytes or len(package)>4_000_000: raise WriteShadowError('$.artifact.size')
    observation=detached(recorder.snapshot())
    return detached(dict(format='NEX-NSL-WRITE-SHADOW-INPUT',schema_version='1.0',nonce=secrets.token_hex(32),
        job=data,business_operation_id=business_operation_id,artifact=artifact,package_hex=package.hex(),
        catalog=catalog_document,trust_profile=trust_profile,verification_keys={k:v.hex() for k,v in verification_keys.items()},observation=observation))


async def compare_recording(recorder,job_factory,*,business_operation_id,artifact,package,catalog_document,
    verification_keys,trust_profile,executable,expected_binary_sha256,timeout_seconds):
    report=dict(slice='R14-S03',status='ERROR',phase=None,path=None,primary_authoritative=True,
        live_shadow_write_calls=0,shadow_reservations=0,shadow_claims=0,shadow_evidence_writes=0,
        automatic_write_retries=0,primary_write_calls=recorder.write_calls,shadow_transport='NOT_STARTED',cleanup_failed=False)
    try:
        if isinstance(timeout_seconds,bool) or not isinstance(timeout_seconds,(int,float)) or not isfinite(timeout_seconds) or not 0<timeout_seconds<=30:
            raise WriteShadowError('$.host.timeout')
        path=Path(executable)
        if path.is_symlink() or path.is_junction() or not path.is_file() or not 0<path.stat().st_size<=134_217_728:
            raise WriteShadowError('$.host.binary')
        if digest(path.read_bytes())!=expected_binary_sha256: raise WriteShadowError('$.host.binary')
        frame=input_frame(recorder,job_factory(),business_operation_id=business_operation_id,artifact=artifact,
            package=package,catalog_document=catalog_document,verification_keys=verification_keys,trust_profile=trust_profile)
        raw=transport.canonical(frame); input_hash=digest(raw)
        with tempfile.TemporaryDirectory(prefix='nex-write-shadow-') as temporary:
            profile=Path(temporary)/'profile.json';profile.write_bytes(transport.canonical(dict(input_hash=input_hash)))
            observed=await transport.run_child([str(path),'--profile',str(profile)],raw,timeout=timeout_seconds)
        report.update(shadow_transport=observed.kind,cleanup_failed=observed.cleanup_failed)
        if observed.result is None: return report
        result=transport.strict_json(observed.result)
        from nsl.data_protection import ensure_no_credential_material
        ensure_no_credential_material(result,'$.shadow_observation')
        if (set(result)!={'format','schema_version','input_hash','observation'}
            or result['format']!='NEX-NSL-WRITE-SHADOW-OBSERVATION' or result['schema_version']!='1.0' or result['input_hash']!=input_hash):
            raise WriteShadowError('$.shadow_observation.binding')
        native=result['observation']
        if set(native)!={'status','view','path'}: raise WriteShadowError('$.shadow_observation.shape')
        if native['status']=='ERROR':
            # Never publish child-selected paths: map to a bounded reviewed set.
            allowed={'$.observation','$.artifact.trust','$.artifact.binding','$.artifact.skill','$.artifact.semantic_hash',
                '$.prefix','$.reads.consumption','$.controls.identity','$.intent.binding','$.intent.arguments',
                '$.contract','$.policy.request','$.guard','$.idempotency.retention','$.idempotency.reservation','$.write_request'}
            report['path']=native['path'] if native['path'] in allowed else '$.shadow_observation'
            return report
        if native['status']!='OBSERVED' or native['path'] is not None or not isinstance(native['view'],dict):
            raise WriteShadowError('$.shadow_observation.shape')
        view=native['view']; phase=view.get('phase')
        if phase not in ('PREFIX','APPROVAL','GUARD','REQUEST','REUSED','PENDING','CONFLICT'): raise WriteShadowError('$.shadow_observation.phase')
        expected=view['expected_request']
        # Python constructs a candidate before its final eligibility gate. A
        # blocked candidate cannot be dispatched; retain that fact explicitly.
        candidate=recorder.write_request
        non_executable=(recorder.decision is not None and recorder.decision.get('eligibility')!='ALLOWED' and recorder.write_calls==0)
        primary_request=None if non_executable else candidate
        request_equal=transport.canonical(expected)==transport.canonical(primary_request)
        guard_equal=recorder.decision is None or transport.canonical(view['decision'])==transport.canonical(recorder.decision)
        record=(recorder.reservation or {}).get('result',{})
        approved=(phase in ('REUSED','PENDING') and record.get('disposition')=='REUSED'
            and (record.get('business_result_ref') is not None)==(phase=='REUSED')
            and expected is None and candidate is not None and recorder.write_calls==1 and guard_equal
            and transport.canonical(view.get('oracle_candidate'))==transport.canonical(candidate))
        status='APPROVED_DIFFERENCE' if approved and not observed.cleanup_failed else 'PASS' if request_equal and guard_equal and not observed.cleanup_failed else 'MISMATCH'
        report.update(status=status,approved_difference='R8-S04-RESERVATION-DISPOSITION' if approved else None,
            phase=phase,equality=dict(expected_request=request_equal,guard=guard_equal),input_hash=input_hash,
            primary_candidate_not_executable=non_executable,primary_candidate_hash=digest(transport.canonical(candidate)),
            primary_request_hash=digest(transport.canonical(primary_request)),shadow_request_hash=digest(transport.canonical(expected)))
    except BaseException:
        # Trusted host programming/configuration, child, decode and cleanup errors
        # are observational; no exception detail or payload reaches the report.
        report['path']='$.shadow_observation'
    return report


async def run_write_shadow(*,primary_execute,job_factory,business_operation_id,artifact,package,catalog_document,
    verification_keys,trust_profile,executable,expected_binary_sha256,timeout_seconds=30.0,comparison_sink=None):
    recorder=PrimaryWriteRecorder(); original=None; primary=None
    try:
        primary=await primary_execute(recorder)
    except BaseException as error:
        original=error
    recorder.sealed=True
    if original is not None and not isinstance(original,Exception):
        report=dict(slice='R14-S03',status='SKIPPED_PRIMARY_CANCELLED',primary_authoritative=True,live_shadow_write_calls=0,automatic_write_retries=0)
    else:
        report=await compare_recording(recorder,job_factory,business_operation_id=business_operation_id,artifact=artifact,
            package=package,catalog_document=catalog_document,verification_keys=verification_keys,trust_profile=trust_profile,executable=executable,
            expected_binary_sha256=expected_binary_sha256,timeout_seconds=timeout_seconds)
    recorder.report=deepcopy(report)
    if comparison_sink is not None:
        try: comparison_sink(deepcopy(report))
        except BaseException: report['delivery_failed']=True
    if original is not None: raise original
    return WriteShadowOutcome(primary,report)
