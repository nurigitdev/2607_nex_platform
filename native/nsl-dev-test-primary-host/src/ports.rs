use crate::{
    HResult, bad,
    broker::{Broker, Cancel},
    controls,
    data::*,
    obj,
};
use nsl_contract::ToolContractCatalog;
use nsl_core::*;
use nsl_runtime::*;
use nsl_write::*;
pub struct Ports<'a> {
    pub broker: &'a Broker,
    pub catalog: &'a ToolContractCatalog,
    pub requested: std::sync::Mutex<Option<WriteAttemptRecord>>,
    pub call: std::sync::Mutex<Option<WriteCallRequest>>,
}
pub fn checkpoint_limits() -> CheckpointLimits {
    let l = nsl_cli::runner_limits();
    CheckpointLimits {
        outer: l.json,
        state: l.json,
        max_decimal_bytes: l.max_decimal_bytes,
    }
}
fn bytes(v: &ValueData) -> HResult<Vec<u8>> {
    canonical_json(v).map_err(|_| bad())
}
impl CheckpointPort for Ports<'_> {
    fn save<'a>(&'a self, c: &'a ExecutionCheckpoint) -> SuspensionPortFuture<'a> {
        Box::pin(async move {
            let v = c
                .to_data(checkpoint_limits())
                .map_err(|_| SuspensionPortError)?;
            self.broker
                .async_call("checkpoint.save", v, Cancel::None)
                .await
                .map(|_| ())
                .map_err(|_| SuspensionPortError)
        })
    }
}
impl ApprovalPort for Ports<'_> {
    fn publish<'a>(&'a self, r: &'a ApprovalRequest) -> SuspensionPortFuture<'a> {
        Box::pin(async move {
            self.broker
                .async_call("approval.publish", r.to_data(), Cancel::None)
                .await
                .map(|_| ())
                .map_err(|_| SuspensionPortError)
        })
    }
}
impl ResumeCheckpointPort for Ports<'_> {
    fn claim<'a>(
        &'a self,
        e: &'a str,
        v: &'a Integer,
        c: &'a str,
    ) -> ResumeClaimFuture<'a, ExecutionCheckpoint> {
        Box::pin(async move {
            let data = self
                .broker
                .async_call(
                    "checkpoint.claim",
                    obj([
                        ("execution_id", e.into()),
                        ("version", ValueData::Number(v.clone())),
                        ("claim_id", c.into()),
                    ]),
                    Cancel::None,
                )
                .await
                .map_err(|_| ResumeClaimError::Unavailable)?;
            ExecutionCheckpoint::from_bytes(
                &bytes(&data).map_err(|_| ResumeClaimError::Unavailable)?,
                checkpoint_limits(),
            )
            .map_err(|_| ResumeClaimError::Unavailable)
        })
    }
    fn release<'a>(&'a self, e: &'a str, v: &'a Integer, c: &'a str) -> ResumeClaimFuture<'a, ()> {
        self.claim_finish("checkpoint.release", e, v, c)
    }
    fn consume<'a>(&'a self, e: &'a str, v: &'a Integer, c: &'a str) -> ResumeClaimFuture<'a, ()> {
        self.claim_finish("checkpoint.consume", e, v, c)
    }
}
impl Ports<'_> {
    fn claim_finish<'a>(
        &'a self,
        method: &'a str,
        e: &'a str,
        v: &'a Integer,
        c: &'a str,
    ) -> ResumeClaimFuture<'a, ()> {
        Box::pin(async move {
            self.broker
                .async_call(
                    method,
                    obj([
                        ("execution_id", e.into()),
                        ("version", ValueData::Number(v.clone())),
                        ("claim_id", c.into()),
                    ]),
                    Cancel::None,
                )
                .await
                .map(|_| ())
                .map_err(|_| ResumeClaimError::Unavailable)
        })
    }
}
impl ApprovalEvidenceVerifier for Ports<'_> {
    fn verify(&self, e: &ApprovalEvidence) -> Result<bool, ApprovalVerifierError> {
        self.broker
            .call("approval.verify", e.to_data())
            .and_then(|v| boolean(&v))
            .map_err(|_| ApprovalVerifierError)
    }
}
impl RuntimePolicyPort for Ports<'_> {
    fn authorize_write(
        &self,
        r: &WritePolicyRequest,
    ) -> Result<PolicyDecision, RuntimePolicyError> {
        self.broker
            .call("policy", r.to_data())
            .and_then(|v| controls::policy(&v))
            .map_err(|_| RuntimePolicyError)
    }
}
impl IdempotencyEvidencePort for Ports<'_> {
    fn reserve<'a>(&'a self, r: &'a IdempotencyEvidenceRecord) -> IdempotencyEvidenceFuture<'a> {
        Box::pin(async move {
            let v = self
                .broker
                .async_call("idempotency.reserve", r.to_data(), Cancel::None)
                .await
                .map_err(|_| IdempotencyPortError)?;
            controls::reservation(&v).map_err(|_| IdempotencyPortError)
        })
    }
}
impl WriteEvidencePort for Ports<'_> {
    fn record_requested<'a>(&'a self, r: &'a WriteAttemptRecord) -> WriteEvidenceFuture<'a> {
        Box::pin(async move {
            let v = self
                .broker
                .async_call("write.requested", r.to_data(), Cancel::None)
                .await
                .map_err(|_| WriteEvidencePortError)?;
            let o = object(&v).map_err(|_| WriteEvidencePortError)?;
            *self.requested.lock().map_err(|_| WriteEvidencePortError)? = Some(r.clone());
            WriteRequestedReceipt::new(WriteRequestedReceiptSpec {
                record_hash: text(o, "record_hash").map_err(|_| WriteEvidencePortError)?,
                durable_ref: text(o, "durable_ref").map_err(|_| WriteEvidencePortError)?,
                persisted_at: time(o, "persisted_at").map_err(|_| WriteEvidencePortError)?,
                durable: flag(o, "durable").map_err(|_| WriteEvidencePortError)?,
            })
            .map_err(|_| WriteEvidencePortError)
        })
    }
}
impl WriteOutcomeEvidencePort for Ports<'_> {
    fn record_outcome<'a>(&'a self, r: &'a WriteOutcomeRecord) -> WriteOutcomeEvidenceFuture<'a> {
        Box::pin(async move {
            let parse = |v: &ValueData| -> HResult<_> {
                let o = object(v)?;
                WriteOutcomeReceipt::new(WriteOutcomeReceiptSpec {
                    record_hash: text(o, "record_hash")?,
                    durable_ref: text(o, "durable_ref")?,
                    persisted_at: time(o, "persisted_at")?,
                })
                .map_err(|_| bad())
            };
            let v = self
                .broker
                .async_call(
                    "write.outcome",
                    obj([
                        ("record", r.to_data()),
                        ("record_hash", r.record_hash().as_str().into()),
                    ]),
                    Cancel::None,
                )
                .await
                .map_err(|_| WriteOutcomeEvidencePortError::Storage)?;
            parse(&v).map_err(|_| WriteOutcomeEvidencePortError::MalformedReceipt)
        })
    }
}
impl WriteExecutionPort for Ports<'_> {
    fn execute<'a>(
        &'a self,
        r: &'a WriteCallRequest,
        c: WriteCancellationSignal,
    ) -> WriteExecutionFuture<'a> {
        Box::pin(async move {
            {
                let mut recorded = self
                    .call
                    .lock()
                    .map_err(|_| WriteProviderError::Exception)?;
                if recorded.is_some() {
                    return Err(WriteProviderError::Exception);
                }
                *recorded = Some(r.clone());
            }
            let v = self
                .broker
                .async_call(
                    "write.execute",
                    controls::request_view(r)
                        .map_err(|_| WriteProviderError::MalformedAcknowledgement)?,
                    Cancel::Write(c),
                )
                .await
                .map_err(|e| match e.0 {
                    "$.provider.cancelled" => WriteProviderError::Cancelled,
                    "$.provider.timeout" => WriteProviderError::Timeout,
                    "$.provider.exception" => WriteProviderError::Exception,
                    _ => WriteProviderError::ConnectionLost,
                })?;
            outcome(&v, r).map_err(|_| WriteProviderError::MalformedAcknowledgement)
        })
    }
}
fn outcome(v: &ValueData, r: &WriteCallRequest) -> HResult<WriteExecutionOutcome> {
    let o = object(v)?;
    let identity = WriteOutcomeIdentity::from_request(r);
    let observed = object(o.get("identity").ok_or_else(bad)?)?;
    let expected = identity.metadata();
    for (k, v) in [
        ("tenant_id", &expected.tenant_id),
        ("business_operation_id", &expected.business_operation_id),
        ("invocation_id", &expected.invocation_id),
        ("node_id", &expected.node_id),
        ("tool_id", &expected.tool_id),
        ("idempotency_key", &expected.idempotency_key),
        ("payload_hash", &expected.payload_hash),
        ("approval_request_id", &expected.approval_request_id),
        ("write_intent_hash", &expected.write_intent_hash),
    ] {
        if text(observed, k)? != *v {
            return Err(bad());
        }
    }
    let opt = |k: &str| optional(o.get(k).ok_or_else(bad)?);
    let evidence = strings(o.get("evidence_refs").ok_or_else(bad)?)?;
    match text(o, "commit_state")?.as_str() {
        "COMMITTED" => Ok(WriteExecutionOutcome::Committed(
            WriteResultEnvelope::new(WriteResultEnvelopeSpec {
                identity,
                value: envelope(o.get("value").ok_or_else(bad)?)?,
                business_reference: text(o, "business_reference")?,
                provider_transaction_id: opt("provider_transaction_id")?,
                committed_at: time(o, "committed_at")?,
                evidence_refs: evidence,
            })
            .map_err(|_| bad())?,
        )),
        state => {
            let s = WriteFailureSpec {
                identity,
                reason_code: text(o, "reason_code")?,
                message: text(o, "message")?,
                provider_transaction_id: opt("provider_transaction_id")?,
                evidence_refs: evidence,
            };
            match state {
                "NOT_COMMITTED" => Ok(WriteExecutionOutcome::NotCommitted(
                    WriteNotCommitted::new(s).map_err(|_| bad())?,
                )),
                "UNKNOWN_COMMIT_STATE" => Ok(WriteExecutionOutcome::Unknown(
                    WriteCommitUnknown::new(s).map_err(|_| bad())?,
                )),
                _ => Err(bad()),
            }
        }
    }
}
fn optional(v: &ValueData) -> HResult<Option<String>> {
    if *v == ValueData::Null {
        Ok(None)
    } else {
        Ok(Some(string(v)?.into()))
    }
}
impl PostWriteVerificationPort for Ports<'_> {
    fn read<'a>(&'a self, r: &'a VerificationRequest) -> VerificationFuture<'a> {
        Box::pin(async move {
            let contract = self
                .catalog
                .resolve(&r.metadata().verification_tool_id, "1.0.0")
                .map_err(|_| VerificationPortError::Malformed)?;
            if contract.capability().known() != Some(ToolCapability::Read) {
                return Err(VerificationPortError::Malformed);
            }
            let parse = |v: &ValueData| -> HResult<_> {
                let o = object(v)?;
                VerificationObservation::new(VerificationObservationSpec {
                    request_hash: text(o, "request_hash")?,
                    business_reference: text(o, "business_reference")?,
                    matched: flag(o, "matched")?,
                    evidence_ref: text(o, "evidence_ref")?,
                    observed_at: time(o, "observed_at")?,
                    reason_code: optional(o.get("reason_code").ok_or_else(bad)?)?,
                })
                .map_err(|_| bad())
            };
            let v = self
                .broker
                .async_call(
                    "verify",
                    r.to_data().map_err(|_| VerificationPortError::Malformed)?,
                    Cancel::None,
                )
                .await
                .map_err(|_| VerificationPortError::Dependency)?;
            parse(&v).map_err(|_| VerificationPortError::Malformed)
        })
    }
}
impl ToolExecutionPort for Ports<'_> {
    fn execute<'a>(
        &'a self,
        r: &'a ToolCallRequest,
        c: CancellationSignal,
    ) -> ToolExecutionFuture<'a> {
        Box::pin(async move {
            let fail = || ToolCallError::Provider("Protected READ failed".into());
            let contract = self
                .catalog
                .resolve(&r.tool_id, &r.tool_version)
                .map_err(|_| fail())?;
            ToolContractValidator.validate_request(r, contract)?;
            let args = ValueData::Object(
                r.arguments
                    .iter()
                    .map(|(k, v)| Ok((k.clone(), envelope_data(v)?)))
                    .collect::<HResult<_>>()
                    .map_err(|_| fail())?,
            );
            let req = obj([
                ("execution_id", r.execution_id.as_str().into()),
                ("invocation_id", r.invocation_id.as_str().into()),
                ("node_id", r.node_id.as_str().into()),
                ("tool_id", r.tool_id.as_str().into()),
                ("tool_version", r.tool_version.as_str().into()),
                ("contract_hash", r.contract_hash.as_str().into()),
                ("arguments", args),
            ]);
            let v = self
                .broker
                .async_call("read", req, Cancel::Read(c))
                .await
                .map_err(|_| fail())?;
            let o = object(&v).map_err(|_| fail())?;
            let env = envelope(o.get("value").ok_or_else(fail)?).map_err(|_| fail())?;
            let result = ToolResultEnvelope {
                invocation_id: text(o, "invocation_id").map_err(|_| fail())?,
                tool_id: text(o, "tool_id").map_err(|_| fail())?,
                tool_version: text(o, "tool_version").map_err(|_| fail())?,
                value: env.value().clone(),
                type_info: env.type_ref().clone(),
                presence: env.presence(),
                completeness: env.completeness(),
                classification: env.classification(),
                result_hash: text(o, "result_hash").map_err(|_| fail())?,
                snapshot_ref: None,
            };
            ToolContractValidator.validate_result_structure(Some(&result), r)?;
            ToolContractValidator.validate_result(&result, contract)?;
            ToolContractValidator.validate_result_hash(&result, 8_388_608)?;
            Ok(result)
        })
    }
}
