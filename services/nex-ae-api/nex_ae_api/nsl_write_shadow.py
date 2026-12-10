"""Explicit WRITE Shadow composition; original Primary remains authoritative."""
from copy import deepcopy
from nex_nsl_write_shadow import run_write_shadow
from .nsl_read_backends import build_v01_skill_execution_job
from .nsl_controlled_write_integration import NslControlledWriteIntegration


def controlled_write_with_observation(recorder,**ports):
    """Instrument the existing orchestration without replacing admitted models."""
    ports['idempotency_port']=recorder.idempotency_port(ports['idempotency_port'])
    ports['write_port']=recorder.write_port(ports['write_port'])
    return NslControlledWriteIntegration(**ports,observation_sink=recorder.on_stage)


async def execute_write_shadow(*,primary_execute,request,context_projection,artifact,business_operation_id,**host):
    def job_factory():
        projected,context,verified=deepcopy((request,context_projection,artifact))
        if (projected['principal_context_ref']!=context['verified_principal']['auth_context_ref']
            or projected['data_policy_ref']!=context['data_policy']['policy_ref']
            or projected['explicit_resource_refs']!=context['explicit_resource_refs']):
            raise ValueError('WRITE Shadow context binding')
        return build_v01_skill_execution_job(request=projected,context_projection=context,artifact=verified)
    return await run_write_shadow(primary_execute=primary_execute,job_factory=job_factory,
        business_operation_id=business_operation_id,artifact=artifact,**host)
