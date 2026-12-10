use crate::{HResult, bad, data::*};
use nsl_core::*;
use nsl_runtime::*;
use nsl_write::*;
use std::collections::BTreeMap;
type Obj = BTreeMap<String, ValueData>;
pub fn policy(v: &ValueData) -> HResult<PolicyDecision> {
    let o = object(v)?;
    PolicyDecision::new(PolicyDecisionSpec {
        decision_id: text(o, "decision_id")?,
        policy_id: text(o, "policy_id")?,
        policy_version: text(o, "policy_version")?,
        tenant_id: text(o, "tenant_id")?,
        subject_id: text(o, "subject_id")?,
        action: text(o, "action")?,
        tool_id: text(o, "tool_id")?,
        business_operation_id: text(o, "business_operation_id")?,
        write_node_id: text(o, "write_node_id")?,
        write_intent_hash: text(o, "write_intent_hash")?,
        evidence_ref: text(o, "evidence_ref")?,
        evaluated_at: time(o, "evaluated_at")?,
        expires_at: time(o, "expires_at")?,
        effect: text(o, "effect")?.parse().map_err(|_| bad())?,
        risk_level: text(o, "risk_level")?.parse().map_err(|_| bad())?,
    })
    .map_err(|_| bad())
}
pub fn business(v: &ValueData) -> HResult<BusinessPreconditionEvidence> {
    let o = object(v)?;
    BusinessPreconditionEvidence::new(BusinessPreconditionEvidenceSpec {
        evidence_id: text(o, "evidence_id")?,
        tenant_id: text(o, "tenant_id")?,
        business_operation_id: text(o, "business_operation_id")?,
        write_node_id: text(o, "write_node_id")?,
        tool_id: text(o, "tool_id")?,
        contract_hash: text(o, "contract_hash")?,
        payload_hash: text(o, "payload_hash")?,
        write_intent_hash: text(o, "write_intent_hash")?,
        evidence_ref: text(o, "evidence_ref")?,
        observed_at: time(o, "observed_at")?,
        expires_at: time(o, "expires_at")?,
        provider_atomic_enforcement: flag(o, "provider_atomic_enforcement")?,
        mechanism: text(o, "mechanism")?.parse().map_err(|_| bad())?,
    })
    .map_err(|_| bad())
}
pub fn provider(v: &ValueData) -> HResult<ProviderIdempotencyEvidence> {
    let o = object(v)?;
    ProviderIdempotencyEvidence::new(ProviderIdempotencyEvidenceSpec {
        tool_id: text(o, "tool_id")?,
        contract_hash: text(o, "contract_hash")?,
        retention_policy: text(o, "retention_policy")?,
        provider_guarantee_ref: text(o, "provider_guarantee_ref")?,
        verified_at: time(o, "verified_at")?,
        guaranteed_until: time(o, "guaranteed_until")?,
        durable_duplicate_guarantee: flag(o, "durable_duplicate_guarantee")?,
    })
    .map_err(|_| bad())
}
pub fn record(v: &ValueData) -> HResult<IdempotencyEvidenceRecord> {
    let o = object(v)?;
    IdempotencyEvidenceRecord::new(IdempotencyEvidenceRecordSpec {
        tenant_id: text(o, "tenant_id")?,
        business_operation_id: text(o, "business_operation_id")?,
        write_node_id: text(o, "write_node_id")?,
        tool_id: text(o, "tool_id")?,
        contract_hash: text(o, "contract_hash")?,
        idempotency_key: text(o, "idempotency_key")?,
        payload_hash: text(o, "payload_hash")?,
        provider_guarantee_ref: text(o, "provider_guarantee_ref")?,
        retained_until: time(o, "retained_until")?,
    })
    .map_err(|_| bad())
}
pub fn bindings(v: &ValueData) -> HResult<ApprovalBindings> {
    let o = object(v)?;
    ApprovalBindings::new(ApprovalBindingsSpec {
        tenant_id: text(o, "tenant_id")?,
        execution_id: text(o, "execution_id")?,
        business_operation_id: text(o, "business_operation_id")?,
        approval_id: text(o, "approval_id")?,
        approval_request_id: text(o, "approval_request_id")?,
        skill_semantic_hash: text(o, "skill_semantic_hash")?,
        payload_hash: text(o, "payload_hash")?,
        write_intent_hash: text(o, "write_intent_hash")?,
    })
    .map_err(|_| bad())
}

pub fn approval(v: &ValueData) -> HResult<ApprovalEvidence> {
    let o = object(v)?;
    let b = bindings(v)?;
    ApprovalEvidence::new(ApprovalEvidenceSpec {
        bindings: ApprovalBindingsSpec {
            tenant_id: b.tenant_id().into(),
            execution_id: b.execution_id().into(),
            business_operation_id: b.business_operation_id().to_string(),
            approval_id: b.approval_id().into(),
            approval_request_id: b.approval_request_id().to_string(),
            skill_semantic_hash: b.skill_semantic_hash().to_string(),
            payload_hash: b.payload_hash().to_string(),
            write_intent_hash: b.write_intent_hash().into(),
        },
        decision: text(o, "decision")?.parse().map_err(|_| bad())?,
        approver_id: text(o, "approver_id")?,
        decided_at: time(o, "decided_at")?,
        expires_at: match o.get("expires_at") {
            Some(ValueData::Null) => None,
            Some(_) => Some(time(o, "expires_at")?),
            _ => return Err(bad()),
        },
        evidence_integrity: text(o, "evidence_integrity")?,
    })
    .map_err(|_| bad())
}
pub fn reservation(v: &ValueData) -> HResult<IdempotencyReservation> {
    let o = exact(v, &["disposition", "evidence", "business_result_ref"], &[])?;
    let d = match string(&o["disposition"])? {
        "CREATED" => IdempotencyDisposition::Created,
        "REUSED" => IdempotencyDisposition::Reused,
        "CONFLICT" => IdempotencyDisposition::Conflict,
        _ => return Err(bad()),
    };
    IdempotencyReservation::new(
        d,
        record(&o["evidence"])?,
        match &o["business_result_ref"] {
            ValueData::Null => None,
            v => Some(string(v)?.into()),
        },
    )
    .map_err(|_| bad())
}
pub fn execution(v: &ValueData, checks: &[CheckResult]) -> HResult<WriteExecutionEvidence> {
    let o = object(v)?;
    let validation = ValidationSummary::from_checks(checks).map_err(|_| bad())?;
    let mut e = WriteExecutionEvidence::new(
        validation
            .spec()
            .status
            .as_str()
            .parse()
            .map_err(|_| bad())?,
    );
    e.approval_status = text(o, "approval_status")?.parse().map_err(|_| bad())?;
    e.approval_evidence_valid = flag(o, "approval_evidence_valid")?;
    e.runtime_preflight_passed = flag(o, "runtime_preflight_passed")?;
    e.current_policy_allowed = flag(o, "current_policy_allowed")?;
    e.tool_preconditions_passed = flag(o, "tool_preconditions_passed")?;
    e.business_preconditions_passed = flag(o, "business_preconditions_passed")?;
    e.intent_binding_valid = flag(o, "intent_binding_valid")?;
    e.idempotency_ready = flag(o, "idempotency_ready")?;
    e.durability_ready = flag(o, "durability_ready")?;
    e.trust_valid = flag(o, "trust_valid")?;
    e.replay_live_write_allowed = flag(o, "replay_live_write_allowed")?;
    Ok(e)
}

pub fn request_view(r: &WriteCallRequest) -> HResult<ValueData> {
    let s = r.metadata();
    let mut m = Obj::new();
    m.insert("tenant_id".into(), s.tenant_id.as_str().into());
    m.insert("execution_id".into(), s.execution_id.as_str().into());
    m.insert(
        "business_operation_id".into(),
        s.business_operation_id.as_str().into(),
    );
    m.insert("invocation_id".into(), s.invocation_id.as_str().into());
    m.insert("node_id".into(), s.node_id.as_str().into());
    m.insert("tool_ref".into(), s.tool_ref.as_str().into());
    m.insert("tool_id".into(), s.tool_id.as_str().into());
    m.insert("contract_hash".into(), s.contract_hash.as_str().into());
    m.insert("idempotency_key".into(), s.idempotency_key.as_str().into());
    m.insert("payload_hash".into(), s.payload_hash.as_str().into());
    m.insert("approval_id".into(), s.approval_id.as_str().into());
    m.insert(
        "approval_request_id".into(),
        s.approval_request_id.as_str().into(),
    );
    m.insert(
        "write_intent_hash".into(),
        s.write_intent_hash.as_str().into(),
    );
    m.insert(
        "business_preconditions".into(),
        s.business_preconditions.to_data(),
    );
    m.insert(
        "trace_refs".into(),
        ValueData::Array(s.trace_refs.iter().map(|s| s.as_str().into()).collect()),
    );
    m.insert(
        "arguments".into(),
        ValueData::Object(
            s.arguments
                .iter()
                .map(|(k, v)| Ok((k.clone(), envelope_data(v)?)))
                .collect::<HResult<_>>()?,
        ),
    );
    Ok(ValueData::Object(m))
}
