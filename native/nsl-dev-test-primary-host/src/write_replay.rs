//! Cold-loadable recorded WRITE replay. No live WRITE provider is retained.
use crate::{HResult, HostError, bad, controls, data::*, obj, snapshots::Store};
use nsl_audit::*;
use nsl_core::*;
use nsl_replay::*;
use nsl_runtime::{ApprovalEvidence, DataHandlingPolicy, ExecutionPrincipal};
use nsl_write::*;

fn optional(v: &ValueData) -> HResult<Option<String>> {
    if *v == ValueData::Null {
        Ok(None)
    } else {
        Ok(Some(string(v)?.into()))
    }
}
fn raw(v: &WriteReplayValue) -> ValueData {
    match v {
        WriteReplayValue::Approval(v) => v.to_data(),
        WriteReplayValue::WriteRequest(v) => v.to_data(),
        WriteReplayValue::CommitOutcome(v) => v.to_data(),
        WriteReplayValue::VerificationOutcome(v) => v.to_data(),
    }
}
fn identity(v: &ValueData) -> HResult<WriteOutcomeIdentity> {
    let o = object(v)?;
    WriteOutcomeIdentity::new(WriteOutcomeIdentitySpec {
        tenant_id: text(o, "tenant_id")?,
        business_operation_id: text(o, "business_operation_id")?,
        invocation_id: text(o, "invocation_id")?,
        node_id: text(o, "node_id")?,
        tool_id: text(o, "tool_id")?,
        idempotency_key: text(o, "idempotency_key")?,
        payload_hash: text(o, "payload_hash")?,
        approval_request_id: text(o, "approval_request_id")?,
        write_intent_hash: text(o, "write_intent_hash")?,
    })
    .map_err(|_| bad())
}
pub(crate) fn decode(kind: &str, data: &ValueData) -> HResult<WriteReplayValue> {
    let required: &[&str] = match kind {
        "APPROVAL" => &[],
        "WRITE_REQUEST" => &[
            "tenant_id",
            "execution_id",
            "business_operation_id",
            "invocation_id",
            "node_id",
            "tool_id",
            "contract_hash",
            "approval_request_id",
            "idempotency_key",
            "payload_hash",
            "write_intent_hash",
            "precondition_evidence_id",
            "requested_at",
        ],
        "COMMIT_OUTCOME" => &[
            "requested_record_hash",
            "identity",
            "commit_state",
            "reason_code",
            "provider_transaction_id",
            "business_reference",
            "evidence_refs",
            "recorded_at",
        ],
        "VERIFICATION_OUTCOME" => &[
            "identity",
            "commit_state",
            "status",
            "business_reference",
            "verification_tool_id",
            "reason_code",
            "evidence_ref",
            "observed_at",
        ],
        _ => return Err(bad()),
    };
    let o = object(data)?;
    if required.iter().any(|k| !o.contains_key(*k)) {
        return Err(bad());
    }
    let v = match kind {
        "APPROVAL" => WriteReplayValue::Approval(controls::approval(data)?),
        "WRITE_REQUEST" => WriteReplayValue::WriteRequest(
            WriteAttemptRecord::new(WriteAttemptRecordSpec {
                tenant_id: text(o, "tenant_id")?,
                execution_id: text(o, "execution_id")?,
                business_operation_id: text(o, "business_operation_id")?,
                invocation_id: text(o, "invocation_id")?,
                node_id: text(o, "node_id")?,
                tool_id: text(o, "tool_id")?,
                contract_hash: text(o, "contract_hash")?,
                approval_request_id: text(o, "approval_request_id")?,
                idempotency_key: text(o, "idempotency_key")?,
                payload_hash: text(o, "payload_hash")?,
                write_intent_hash: text(o, "write_intent_hash")?,
                precondition_evidence_id: text(o, "precondition_evidence_id")?,
                requested_at: time(o, "requested_at")?,
            })
            .map_err(|_| bad())?,
        ),
        "COMMIT_OUTCOME" => WriteReplayValue::CommitOutcome(
            WriteOutcomeRecord::new(WriteOutcomeRecordSpec {
                requested_record_hash: text(o, "requested_record_hash")?,
                identity: identity(&o["identity"])?,
                commit_state: text(o, "commit_state")?.parse().map_err(|_| bad())?,
                reason_code: optional(o.get("reason_code").ok_or_else(bad)?)?,
                provider_transaction_id: optional(
                    o.get("provider_transaction_id").ok_or_else(bad)?,
                )?,
                business_reference: optional(o.get("business_reference").ok_or_else(bad)?)?,
                evidence_refs: strings(&o["evidence_refs"])?,
                recorded_at: time(o, "recorded_at")?,
            })
            .map_err(|_| bad())?,
        ),
        "VERIFICATION_OUTCOME" => WriteReplayValue::VerificationOutcome(
            VerificationResult::new(VerificationResultSpec {
                identity: identity(&o["identity"])?,
                commit_state: text(o, "commit_state")?.parse().map_err(|_| bad())?,
                status: text(o, "status")?.parse().map_err(|_| bad())?,
                business_reference: text(o, "business_reference")?,
                verification_tool_id: optional(o.get("verification_tool_id").ok_or_else(bad)?)?,
                reason_code: optional(o.get("reason_code").ok_or_else(bad)?)?,
                evidence_ref: optional(o.get("evidence_ref").ok_or_else(bad)?)?,
                observed_at: if o.get("observed_at") == Some(&ValueData::Null) {
                    None
                } else {
                    Some(time(o, "observed_at")?)
                },
            })
            .map_err(|_| bad())?,
        ),
        _ => return Err(bad()),
    };
    if raw(&v) != *data {
        return Err(bad());
    }
    Ok(v)
}
impl ProtectedWriteReplayStore for Store<'_> {
    fn put_protected(
        &self,
        tenant: &str,
        value: &WriteReplayValue,
        class: DataClassification,
        days: &Integer,
    ) -> SnapshotResult<SnapshotRef> {
        if !matches!(
            class,
            DataClassification::Confidential | DataClassification::Restricted
        ) {
            return Err(SnapshotError::new(
                SnapshotErrorKind::Scope,
                "$.classification",
            ));
        }
        let v = SnapshotValue::Encoded(obj([
            ("kind", value.kind().as_str().into()),
            ("body", raw(value)),
        ]));
        self.put(
            tenant,
            &v,
            class,
            days,
            Some(&SnapshotValue::Encoded(value.snapshot_data())),
        )
    }
    fn get_protected(
        &self,
        r: &SnapshotRef,
        p: &ExecutionPrincipal,
    ) -> SnapshotResult<WriteReplayValue> {
        if !matches!(
            r.classification,
            DataClassification::Confidential | DataClassification::Restricted
        ) {
            return Err(SnapshotError::new(
                SnapshotErrorKind::Scope,
                "$.classification",
            ));
        }
        let SnapshotValue::Encoded(data) = self.get(r, p)? else {
            return Err(SnapshotError::new(
                SnapshotErrorKind::Integrity,
                "$.snapshot.kind",
            ));
        };
        let checked = || -> HResult<WriteReplayValue> {
            let o = exact(&data, &["kind", "body"], &[])?;
            let v = decode(&text(o, "kind")?, &o["body"])?;
            if v.snapshot_hash(crate::read_replay::replay_limits())
                .map_err(|_| bad())?
                != r.value_hash
            {
                return Err(bad());
            }
            Ok(v)
        };
        checked().map_err(|_| SnapshotError::new(SnapshotErrorKind::Integrity, "$.snapshot.value"))
    }
}
pub struct WriteComparison<'a, 'b> {
    pub store: &'a Store<'b>,
    pub principal: &'a ExecutionPrincipal,
    pub policy: &'a DataHandlingPolicy,
    pub semantic: &'a str,
    pub approval: &'a ApprovalEvidence,
    pub requested: Option<&'a WriteAttemptRecord>,
    pub call: Option<&'a WriteCallRequest>,
    pub outcome: Option<&'a WriteOutcomeRecord>,
    pub verification: Option<&'a VerificationResult>,
}
pub async fn compare(input: WriteComparison<'_, '_>) -> ValueData {
    let WriteComparison {
        store,
        principal,
        policy,
        semantic,
        approval,
        requested,
        call,
        outcome,
        verification,
    } = input;
    let run = || async {
        let r = requested.ok_or(HostError("$.replay.request"))?;
        let call = call.ok_or(HostError("$.replay.call"))?;
        let outcome = outcome.ok_or(HostError("$.replay.outcome"))?;
        let m = r.metadata();
        let limits = crate::read_replay::replay_limits();
        let identity = WriteReplayIdentity::new(WriteReplayIdentitySpec {
            tenant_id: m.tenant_id.clone(),
            execution_id: m.execution_id.clone(),
            business_operation_id: m.business_operation_id.clone(),
            skill_semantic_hash: semantic.into(),
            node_id: m.node_id.clone(),
            approval_request_id: m.approval_request_id.clone(),
            payload_hash: m.payload_hash.clone(),
            write_intent_hash: m.write_intent_hash.clone(),
            idempotency_key: Some(m.idempotency_key.clone()),
        })
        .map_err(|_| bad())?;
        let spec = WriteReplayEvidenceSpec {
            identity,
            approval: approval.clone(),
            write_request: Some(r.clone()),
            commit_outcome: Some(outcome.clone()),
            verification_outcome: verification.cloned(),
        };
        let composer = WriteReplayEvidenceComposer::new(
            store,
            policy.snapshot_retention_days().clone(),
            DataClassification::Confidential,
            limits,
        )
        .map_err(|_| bad())?;
        let bundle = composer
            .compose(&spec)
            .map_err(|_| HostError("$.replay.compose"))?;
        // Open through the protected store, reconstructing every typed value;
        // no cache of the original in-memory spec participates in replay.
        let loader = WriteReplayEvidenceLoader::new(store, limits);
        let mut replay = ReplayWriteSession::open(&bundle, &loader, principal, limits)
            .map_err(|_| HostError("$.replay.load"))?;
        let observed = replay
            .execute_write(call)
            .await
            .map_err(|_| HostError("$.replay.write"))?;
        replay
            .assert_complete()
            .map_err(|_| HostError("$.replay.unconsumed"))?;
        if observed.outcome() != outcome
            || observed.side_effect_performed()
            || observed.automatic_retry_allowed()
        {
            return Err(bad());
        }
        let raw_call = controls::request_view(call)?;
        let call_ref = store
            .put(
                &m.tenant_id,
                &SnapshotValue::Encoded(raw_call),
                DataClassification::Confidential,
                policy.snapshot_retention_days(),
                None,
            )
            .map_err(|_| HostError("$.replay.call_snapshot"))?;
        Ok::<_, HostError>(obj([
            ("status", "MATCH".into()),
            ("bundle", bundle.to_data()),
            ("call_ref", call_ref.to_data()),
            ("recorded_write_calls", ValueData::Number(1.into())),
            ("live_write_calls", ValueData::Number(0.into())),
            ("automatic_write_retries", ValueData::Number(0.into())),
        ]))
    };
    match Box::pin(run()).await {
        Ok(v) => v,
        Err(e) => obj([
            ("status", "ERROR".into()),
            ("path", e.0.into()),
            ("live_write_calls", ValueData::Number(0.into())),
            ("automatic_write_retries", ValueData::Number(0.into())),
        ]),
    }
}

#[cfg(test)]
#[path = "../tests/write_replay.rs"]
mod tests;
