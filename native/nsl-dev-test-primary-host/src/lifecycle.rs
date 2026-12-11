//! Real native wire/progress/audit evidence, never an OBSERVED-view conversion.
use crate::{HResult, HostError, bad, broker::Broker, data::*, obj};
use nsl_audit::{
    AuditCorrelation, AuditInput, AuditPolicy, AuditPrincipal, AuditRecorder, InMemoryAuditSink,
};
use nsl_core::*;
use nsl_integration::*;
use nsl_runtime::ExecutionResult;

fn progress(
    job: &SkillExecutionJob,
    sequence: i64,
    state: ProgressState,
    result: Option<&ExecutionResult>,
    broker: &Broker,
) -> HResult<()> {
    let s = job.spec();
    let event = ProgressEvent::new(
        ProgressEventSpec {
            execution_id: s.execution_id.clone(),
            sequence: sequence.into(),
            state,
            skill_id: s.skill_id.clone(),
            skill_version: s.skill_version.clone(),
            runtime_status: result.map(|r| r.status.as_str().into()),
            error_code: result.and_then(|r| r.error.as_ref().map(|e| e.code.clone())),
        },
        nsl_cli::runner_limits(),
    )
    .map_err(|_| HostError("$.progress"))?;
    broker.call("progress", event.to_data())?;
    Ok(())
}
pub fn begin(job: &SkillExecutionJob, action: &str, broker: &Broker) -> HResult<()> {
    if !matches!(action, "READ" | "SUSPEND" | "RESUME") {
        return Err(HostError("$.action"));
    }
    if action != "RESUME" {
        let value = job.to_data();
        let hash =
            nsl_audit::value_hash(&value, nsl_cli::runner_limits().json).map_err(|_| bad())?;
        let receipt = broker.call(
            "snapshot.job",
            obj([
                ("value", value),
                ("value_hash", ValueData::String(hash.clone())),
            ]),
        )?;
        let r = object(&receipt)?;
        if text(r, "value_hash")? != hash
            || !flag(r, "durable")?
            || text(r, "durable_ref")?.is_empty()
        {
            return Err(HostError("$.snapshot.receipt"));
        }
        progress(job, 1, ProgressState::Started, None, broker)?;
        progress(job, 2, ProgressState::SkillResolved, None, broker)?;
        progress(job, 3, ProgressState::Running, None, broker)?;
    }
    Ok(())
}
pub fn finish(
    job: &SkillExecutionJob,
    phase: &str,
    result: Option<&ExecutionResult>,
    evidence: ValueData,
    broker: &Broker,
) -> HResult<ValueData> {
    let Some(result) = result else {
        // No fabricated RuntimeResult, including when a durable port fails.
        return Err(HostError("$.native.result_unavailable"));
    };
    let s = job.spec();
    if result.execution_id != s.execution_id
        || result.skill_id != s.skill_id
        || result.skill_version != s.skill_version
        || result.semantic_hash != s.expected_semantic_hash
    {
        return Err(HostError("$.result.identity"));
    }
    let envelope = RuntimeResultEnvelope::new(result, nsl_cli::runner_limits())
        .map_err(|_| HostError("$.result"))?;
    let envelope = envelope.to_data();
    let principal = s.principal.principal();
    let sink = InMemoryAuditSink::default();
    let mut audit = AuditRecorder::new(
        &sink,
        AuditPolicy::new(
            s.data_policy.policy().max_trace_classification(),
            s.data_policy.policy().audit_retention_days().clone(),
        )
        .map_err(|_| HostError("$.audit.policy"))?,
        AuditCorrelation {
            execution_id: s.execution_id.clone(),
            skill_id: s.skill_id.clone(),
            skill_version: s.skill_version.clone(),
            semantic_hash: s.expected_semantic_hash.clone(),
            runtime_version: "0.2.1".into(),
            principal: AuditPrincipal {
                tenant_id: Some(principal.tenant_id.clone()),
                subject_id: Some(principal.subject_id.clone()),
                auth_context_ref: Some(principal.auth_context_ref.clone()),
            },
        },
        nsl_cli::runner_limits().json,
    )
    .map_err(|_| HostError("$.audit"))?;
    let payload = obj([
        ("phase", phase.into()),
        ("runtime_status", result.status.as_str().into()),
        (
            "result_hash",
            ValueData::String(crate::digest(
                &canonical_json(&envelope).map_err(|_| bad())?,
            )),
        ),
    ]);
    audit
        .emit(
            "NATIVE_EXECUTION_RESULT",
            &AuditInput::from(&payload),
            DataClassification::Internal,
            None,
            None,
        )
        .map_err(|_| HostError("$.audit"))?;
    let events = sink
        .events()
        .map_err(|_| HostError("$.audit"))?
        .iter()
        .map(|e| e.to_data())
        .collect();
    let execution = obj([
        ("phase", phase.into()),
        ("result_envelope", envelope),
        ("evidence", evidence),
        ("audit_events", ValueData::Array(events)),
    ]);
    // The host persists the exact admitted native Result/audit before publication.
    let receipt = broker.call("result.store", execution.clone())?;
    let r = object(&receipt)?;
    if text(r, "result_hash")? != crate::digest(&canonical_json(&execution).map_err(|_| bad())?)
        || !flag(r, "durable")?
        || text(r, "durable_ref")?.is_empty()
    {
        return Err(HostError("$.result.receipt"));
    }
    if result.status != ExecutionStatus::WaitingForApproval {
        progress(
            job,
            4,
            if result.status == ExecutionStatus::Completed {
                ProgressState::Completed
            } else {
                ProgressState::Failed
            },
            Some(result),
            broker,
        )?;
    }
    Ok(execution)
}
