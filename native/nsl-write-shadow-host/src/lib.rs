#![forbid(unsafe_code)]
//! Observational comparison only; no live WRITE, reservation or claim ports.
mod controls;
mod data;
mod replay;
use data::*;
use nsl_contract::ToolCapability;
use nsl_core::*;
use nsl_integration::SkillExecutionJob;
use nsl_ir::NsoLimits;
use nsl_package::*;
use nsl_runtime::*;
use nsl_write::*;
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    io::{Read, Write},
    path::Path,
    sync::{Arc, Mutex},
};
pub type HResult<T> = Result<T, ShadowError>;
#[derive(Debug)]
pub struct ShadowError(pub &'static str);
pub fn bad() -> ShadowError {
    ShadowError("$.observation")
}
pub fn digest(b: &[u8]) -> String {
    PayloadHash::from_digest(Sha256::digest(b).into()).to_string()
}
fn obj(items: impl IntoIterator<Item = (&'static str, ValueData)>) -> ValueData {
    ValueData::Object(items.into_iter().map(|(k, v)| (k.into(), v)).collect())
}
fn decode_hex(v: &ValueData) -> HResult<Vec<u8>> {
    let s = string(v)?;
    if s.len() % 2 != 0 || s.len() > 8_388_608 || !s.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err(bad());
    }
    s.as_bytes()
        .as_chunks::<2>()
        .0
        .iter()
        .map(|p| {
            u8::from_str_radix(std::str::from_utf8(p).map_err(|_| bad())?, 16).map_err(|_| bad())
        })
        .collect()
}
fn options() -> RuntimeOptions {
    let l = nsl_cli::runner_limits();
    RuntimeOptions {
        nso_limits: NsoLimits {
            max_bytes: l.json.max_bytes,
            max_depth: l.json.max_depth,
            max_nodes: l.json.max_nodes,
        },
        max_decimal_bytes: l.max_decimal_bytes,
        environment: RuntimeEnvironment::Production,
    }
}
fn limits() -> WriteSnapshotLimits {
    let l = nsl_cli::runner_limits();
    WriteSnapshotLimits {
        canonical: WriteLimits {
            canonical: l.json,
            max_decimal_bytes: l.max_decimal_bytes,
        },
        metadata: SnapshotMetadataLimits {
            max_depth: 128,
            max_nodes: 100_000,
            max_text_bytes: 8_388_608,
        },
    }
}
struct RecordedVerifier(bool);
impl ApprovalEvidenceVerifier for RecordedVerifier {
    fn verify(&self, _: &ApprovalEvidence) -> Result<bool, ApprovalVerifierError> {
        Ok(self.0)
    }
}
fn blocked(phase: &str, reason: ValueData) -> ValueData {
    obj([
        ("phase", phase.into()),
        ("decision", reason),
        ("expected_request", ValueData::Null),
    ])
}
async fn compare(v: &ValueData) -> HResult<ValueData> {
    let o = exact(
        v,
        &[
            "format",
            "schema_version",
            "nonce",
            "job",
            "business_operation_id",
            "artifact",
            "package_hex",
            "catalog",
            "verification_keys",
            "trust_profile",
            "observation",
        ],
        &[],
    )?;
    if text(o, "format")? != "NEX-NSL-WRITE-SHADOW-INPUT"
        || text(o, "schema_version")? != "1.0"
        || text(o, "nonce")?.len() != 64
    {
        return Err(bad());
    }
    ensure_no_credential_material(v).map_err(|_| bad())?;
    let job =
        SkillExecutionJob::from_data(&o["job"], nsl_cli::runner_limits()).map_err(|_| bad())?;
    let mut keys = BTreeMap::new();
    for (k, v) in object(&o["verification_keys"])? {
        let bytes = decode_hex(v)?;
        keys.insert(k.clone(), bytes);
    }
    let keys = Ed25519TrustStore::new(keys).map_err(|_| bad())?;
    let l = nsl_cli::runner_limits();
    let package = NspVerifier::new(
        NspVerificationPolicy::production(),
        NspCodecLimits {
            archive: NspLimits {
                max_package_bytes: l.json.max_bytes,
                max_members: 128,
                max_member_bytes: l.json.max_bytes,
                max_total_uncompressed_bytes: l.json.max_bytes,
            },
            manifest: l.json,
            nso: options().nso_limits,
        },
        Some(&keys),
    )
    .verify(&decode_hex(&o["package_hex"])?)
    .map_err(|_| ShadowError("$.artifact.trust"))?;
    let artifact = object(&o["artifact"])?;
    if ![
        "package_hash",
        "signing_key_id",
        "publisher_id",
        "trust_evidence",
    ]
    .iter()
    .all(|k| artifact.contains_key(*k))
    {
        return Err(bad());
    }
    if package.package_hash() != text(artifact, "package_hash")?
        || package.signature().map(|s| s.key_id())
            != Some(text(artifact, "signing_key_id")?.as_str())
    {
        return Err(ShadowError("$.artifact.binding"));
    }
    let spec = job.spec();
    let skill = package
        .skills()
        .iter()
        .find(|m| {
            m.skill().skill_id == spec.skill_id && m.skill().skill_version == spec.skill_version
        })
        .ok_or(ShadowError("$.artifact.skill"))?
        .skill();
    if skill.semantic_hash.as_str() != spec.expected_semantic_hash {
        return Err(ShadowError("$.artifact.semantic_hash"));
    }
    let skill = Arc::new(skill.clone());
    let catalog = catalog(&o["catalog"])?;
    let observation = exact(
        &o["observation"],
        &[
            "reads",
            "prefix",
            "policy",
            "reservation",
            "write_request",
            "approval",
            "approval_verified",
            "controls",
        ],
        &[],
    )?;
    let rows = array(&observation["reads"])?;
    if rows.len() > 10_000 {
        return Err(bad());
    }
    let reads = replay::ReadReplay {
        rows,
        catalog: &catalog,
        state: Mutex::new((0, false)),
    };
    let request = job.to_runtime_request().map_err(|_| bad())?;
    let business_id = text(o, "business_operation_id")?;
    let request = ExecutionRequest::new(
        request.identity().execution_id().into(),
        request.inputs().clone(),
        request.runtime_context().clone(),
        request.security_context().clone(),
        Some(business_id.clone()),
    )
    .map_err(|_| bad())?;
    let auth = StaticReadAuthorizer::default();
    let measurements = InMemoryToolMeasurementSink::default();
    let trusted = object(&artifact["trust_evidence"])?;
    if text(trusted, "trust_status")? != "VALID" || text(trusted, "governance_status")? != "ACTIVE"
    {
        return Err(ShadowError("$.artifact.trust"));
    }
    let publisher = text(artifact, "publisher_id")?;
    let policy_id = text(trusted, "trust_policy_id")?;
    let verified_at = time(trusted, "verified_at")?;
    let a = nsl_trust::trusted_artifacts(&package, publisher, policy_id, verified_at)
        .map_err(|_| bad())?
        .into_iter()
        .find(|a| a.skill() == skill.as_ref())
        .ok_or_else(bad)?;
    let t = exact(
        &o["trust_profile"],
        &[
            "tenant_id",
            "environment",
            "trust_policy_id",
            "expected_package_id",
            "expected_artifact_hash",
            "expected_semantic_hash",
            "trusted_publisher_ids",
            "trusted_signing_key_ids",
            "max_trust_age_seconds",
            "allow_unsigned_development",
        ],
        &[],
    )?;
    if text(t, "environment")? != "PRODUCTION" {
        return Err(ShadowError("$.artifact.trust"));
    }
    let optional = |k: &str| {
        t.get(k)
            .filter(|v| **v != ValueData::Null)
            .map(string)
            .transpose()
            .map(|v| v.map(str::to_string))
    };
    let age = match t.get("max_trust_age_seconds") {
        Some(ValueData::Number(n)) => Some(n.as_str().parse().map_err(|_| bad())?),
        Some(ValueData::Null) => None,
        _ => return Err(bad()),
    };
    let profile = nsl_trust::ExecutionTrustProfile::new(nsl_trust::ExecutionTrustProfileSpec {
        tenant_id: text(t, "tenant_id")?,
        environment: nsl_trust::TrustEnvironment::Production,
        trust_policy_id: optional("trust_policy_id")?,
        expected_package_id: optional("expected_package_id")?,
        expected_artifact_hash: optional("expected_artifact_hash")?,
        expected_semantic_hash: optional("expected_semantic_hash")?,
        trusted_publisher_ids: strings(&t["trusted_publisher_ids"])?.into_iter().collect(),
        trusted_signing_key_ids: strings(&t["trusted_signing_key_ids"])?
            .into_iter()
            .collect(),
        max_trust_age_seconds: age,
        allow_unsigned_development: flag(t, "allow_unsigned_development")?,
    })
    .map_err(|_| bad())?;
    let checked_at = match &observation["controls"] {
        ValueData::Object(c) => time(c, "evaluated_at")?,
        _ => verified_at,
    };
    let runtime = RuntimeEngine::new(&catalog, &reads, &auth, &measurements, options()).with_trust(
        RuntimeTrustConfiguration::new(Arc::new(a), Arc::new(profile), checked_at),
    );
    let clock = SystemRuntimeClock::default();
    let cp = CheckpointCoordinator::for_oracle(CheckpointLimits {
        outer: l.json,
        state: l.json,
        max_decimal_bytes: l.max_decimal_bytes,
    });
    let prefix = runtime
        .prepare_controlled(skill.clone(), request, &clock, &cp, limits())
        .await
        .map_err(|_| ShadowError("$.prefix"))?;
    reads
        .consumed()
        .map_err(|_| ShadowError("$.reads.consumption"))?;
    let prefix_data = prefix
        .result()
        .to_data(l.max_decimal_bytes)
        .map_err(|_| bad())?;
    let pd = object(&prefix_data)?;
    let expected_prefix = obj([
        ("status", pd["status"].clone()),
        ("completeness", pd["completeness"].clone()),
        ("checks", pd["checks"].clone()),
        ("error", pd["error"].clone()),
    ]);
    if observation["prefix"] != expected_prefix {
        return Err(ShadowError("$.prefix"));
    }
    let Some(intent) = prefix.intent() else {
        return Ok(blocked(
            "PREFIX",
            obj([("status", prefix.result().status.as_str().into())]),
        ));
    };
    let ctx = prefix.context().ok_or_else(bad)?;
    let c = exact(
        &observation["controls"],
        &[
            "intent",
            "contract",
            "execution",
            "business",
            "provider",
            "invocation_id",
            "approval_request_id",
            "trace_refs",
            "evaluated_at",
            "required_until",
            "requested_at",
            "principal",
            "execution_id",
            "business_operation_id",
            "checks",
        ],
        &[],
    )?;
    if text(c, "execution_id")? != spec.execution_id
        || text(c, "business_operation_id")? != business_id
        || c.get("principal") != object(&o["job"])?.get("principal")
    {
        return Err(ShadowError("$.controls.identity"));
    }
    let i = intent.metadata();
    let expected_intent = object(c.get("intent").ok_or_else(bad)?)?;
    for (k, value) in [
        ("tenant_id", &i.tenant_id),
        ("business_operation_id", &i.business_operation_id),
        ("node_id", &i.node_id),
        ("tool_id", &i.tool_id),
        ("tool_ref", &i.tool_ref),
        ("approval_id", &i.approval_id),
        ("skill_semantic_hash", &i.skill_semantic_hash),
        ("payload_hash", &i.payload_hash),
        ("write_intent_hash", &i.write_intent_hash),
    ] {
        if text(expected_intent, k)? != *value {
            return Err(ShadowError("$.intent.binding"));
        }
    }
    let expected_args = object(expected_intent.get("canonical_arguments").ok_or_else(bad)?)?
        .iter()
        .map(|(k, v)| Ok((k.clone(), envelope(v)?)))
        .collect::<HResult<BTreeMap<_, _>>>()?;
    if expected_args != *intent.canonical_arguments() {
        return Err(ShadowError("$.intent.arguments"));
    }
    let proof = controls::approval(&observation["approval"])?;
    let expected = ApprovalBindings::new(ApprovalBindingsSpec {
        tenant_id: i.tenant_id.clone(),
        execution_id: spec.execution_id.clone(),
        business_operation_id: business_id.clone(),
        approval_id: i.approval_id.clone(),
        approval_request_id: text(c, "approval_request_id")?,
        skill_semantic_hash: i.skill_semantic_hash.clone(),
        payload_hash: i.payload_hash.clone(),
        write_intent_hash: i.write_intent_hash.clone(),
    })
    .map_err(|_| bad())?;
    let now = time(c, "evaluated_at")?;
    let valid = ApprovalEvidenceValidator
        .validate(
            &proof,
            &expected,
            &RecordedVerifier(boolean(&observation["approval_verified"])?),
            &RecordedApprovalClock(now),
        )
        .map_err(|_| bad())?;
    if !valid.approval_gate_passed() {
        return Ok(blocked("APPROVAL", valid.to_data()));
    }
    let declared = skill
        .required_tools
        .iter()
        .find(|r| r.tool_ref == i.tool_ref)
        .ok_or_else(bad)?;
    let contract = catalog
        .resolve(&declared.tool_id, &declared.version)
        .map_err(|_| bad())?;
    let contract_evidence = WriteContractEvidence::new(WriteContractEvidenceSpec {
        tool_id: contract.tool_id().into(),
        contract_hash: contract.contract_hash().map_err(|_| bad())?.to_string(),
        capability: ToolCapability::Write,
        risk_level: contract.risk_level().ok_or_else(bad)?,
        preconditions_supported: contract
            .write_semantics()
            .ok_or_else(bad)?
            .preconditions_supported(),
    })
    .map_err(|_| bad())?;
    if contract_evidence.to_data() != c["contract"] {
        return Err(ShadowError("$.contract"));
    }
    let preconditions = controls::business(&c["business"])?;
    let p = &ctx.security_context().principal;
    let guardctx = WriteGuardContext {
        principal: WritePrincipal {
            tenant_id: &p.tenant_id,
            subject_id: &p.subject_id,
            actor_type: &p.actor_type,
            roles: &p.roles,
            scopes: &p.scopes,
            auth_context_ref: &p.auth_context_ref,
            verified: p.verification == PrincipalVerification::Verified,
            on_behalf_of: p.on_behalf_of.as_deref(),
        },
        business_operation_id: Some(&business_id),
    };
    let policy = exact(&observation["policy"], &["request", "decision"], &[])?;
    let decision = controls::policy(&policy["decision"])?;
    if write_policy_request(intent, guardctx, &contract_evidence)
        .map_err(|_| bad())?
        .to_data()
        != policy["request"]
    {
        return Err(ShadowError("$.policy.request"));
    }
    let mut execution = controls::execution(&c["execution"], &ctx.checks)?;
    execution.approval_status = valid.approval_status();
    execution.approval_evidence_valid = true;
    let guard = WriteGuard::default()
        .evaluate(
            WriteGuardRequest {
                skill: &skill,
                intent,
                context: guardctx,
                current_contract: contract,
                contract_evidence: &contract_evidence,
                execution_evidence: &execution,
                policy_decision: Some(&decision),
                business_preconditions: Some(&preconditions),
            },
            now,
        )
        .map_err(|_| ShadowError("$.guard"))?;
    if guard.eligibility() != PreWriteEligibility::Allowed {
        return Ok(blocked("GUARD", guard.to_data()));
    }
    let provider = controls::provider(&c["provider"])?;
    IdempotencyRetentionValidator
        .validate(intent, contract, &provider, now, time(c, "required_until")?)
        .map_err(|_| ShadowError("$.idempotency.retention"))?;
    let identity = idempotency_identity(intent).map_err(|_| bad())?;
    let recorded = exact(&observation["reservation"], &["proposed", "result"], &[])?;
    let reservation = controls::reservation(&recorded["result"])?;
    let expected_record = IdempotencyEvidenceRecord::new(IdempotencyEvidenceRecordSpec {
        tenant_id: i.tenant_id.clone(),
        business_operation_id: business_id.clone(),
        write_node_id: i.node_id.clone(),
        tool_id: i.tool_id.clone(),
        contract_hash: contract.contract_hash().map_err(|_| bad())?.to_string(),
        idempotency_key: identity.idempotency_key().to_string(),
        payload_hash: i.payload_hash.clone(),
        provider_guarantee_ref: provider.metadata().provider_guarantee_ref.clone(),
        retained_until: provider.metadata().guaranteed_until,
    })
    .map_err(|_| bad())?;
    if reservation.evidence() != &expected_record
        || controls::record(&recorded["proposed"])? != expected_record
    {
        return Err(ShadowError("$.idempotency.reservation"));
    }
    let traces = strings(&c["trace_refs"])?;
    if reservation.disposition() == IdempotencyDisposition::Conflict {
        return Ok(blocked("CONFLICT", guard.to_data()));
    }
    let prepared = WriteCallRequestBuilder
        .build(
            WriteCallBuildRequest {
                intent,
                context: WriteCallContext {
                    tenant_id: &i.tenant_id,
                    execution_id: &spec.execution_id,
                    business_operation_id: Some(&business_id),
                },
                contract_evidence: &contract_evidence,
                reservation: &reservation,
                approval_request_id: &text(c, "approval_request_id")?,
                invocation_id: &text(c, "invocation_id")?,
                business_preconditions: &preconditions,
                trace_refs: &traces,
            },
            limits(),
        )
        .map_err(|_| ShadowError("$.write_request"))?;
    let mut output = match prepared {
        WriteCallPreparation::Created(p) => obj([
            ("phase", "REQUEST".into()),
            ("decision", guard.to_data()),
            ("expected_request", controls::request_view(p.request())?),
        ]),
        WriteCallPreparation::Reused(_) => blocked("REUSED", guard.to_data()),
        WriteCallPreparation::Pending(_) => blocked("PENDING", guard.to_data()),
    };
    if reservation.disposition() == IdempotencyDisposition::Reused {
        // Comparison model only: no CREATED preparation or live handoff.
        let candidate = WriteCallRequest::new(
            &WriteCallRequestSpec {
                tenant_id: i.tenant_id.clone(),
                execution_id: spec.execution_id.clone(),
                business_operation_id: business_id.clone(),
                invocation_id: text(c, "invocation_id")?,
                node_id: i.node_id.clone(),
                tool_ref: i.tool_ref.clone(),
                tool_id: i.tool_id.clone(),
                contract_hash: contract_evidence.metadata().contract_hash.clone(),
                arguments: intent.canonical_arguments().clone(),
                idempotency_key: reservation.evidence().idempotency_key().to_string(),
                payload_hash: i.payload_hash.clone(),
                approval_id: i.approval_id.clone(),
                approval_request_id: text(c, "approval_request_id")?,
                write_intent_hash: i.write_intent_hash.clone(),
                business_preconditions: preconditions.clone(),
                trace_refs: traces,
            },
            limits(),
        )
        .map_err(|_| bad())?;
        if let ValueData::Object(m) = &mut output {
            m.insert(
                "oracle_candidate".into(),
                controls::request_view(&candidate)?,
            );
        }
    }
    if let ValueData::Object(m) = &mut output {
        m.insert("idempotency_identity".into(), identity.to_data());
        m.insert("payload_hash".into(), i.payload_hash.as_str().into());
        m.insert(
            "write_intent_hash".into(),
            i.write_intent_hash.as_str().into(),
        );
    }
    Ok(output)
}
pub fn evaluate(raw: &[u8]) -> HResult<ValueData> {
    let value = parse_json_with_limits(raw, nsl_cli::runner_limits().json).map_err(|_| bad())?;
    if canonical_json(&value).map_err(|_| bad())? != raw {
        return Err(bad());
    }
    tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .build()
        .map_err(|_| bad())?
        .block_on(Box::pin(compare(&value)))
}
pub fn serve(input: &mut dyn Read, output: &mut dyn Write, profile: &Path) -> HResult<()> {
    let meta = std::fs::symlink_metadata(profile).map_err(|_| bad())?;
    if !meta.is_file() || meta.file_type().is_symlink() || meta.len() > 4096 {
        return Err(bad());
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if meta.file_attributes() & 0x400 != 0 {
            return Err(bad());
        }
    }
    let profile = parse_json_with_limits(
        &std::fs::read(profile).map_err(|_| bad())?,
        nsl_cli::runner_limits().json,
    )
    .map_err(|_| bad())?;
    let p = exact(&profile, &["input_hash"], &[])?;
    let mut raw = Vec::new();
    input
        .take(8_388_609)
        .read_to_end(&mut raw)
        .map_err(|_| bad())?;
    if raw.is_empty() || raw.len() > 8_388_608 || digest(&raw) != text(p, "input_hash")? {
        return Err(bad());
    }
    let observation = match evaluate(&raw) {
        Ok(v) => obj([
            ("status", "OBSERVED".into()),
            ("view", v),
            ("path", ValueData::Null),
        ]),
        Err(e) => obj([
            ("status", "ERROR".into()),
            ("view", ValueData::Null),
            ("path", e.0.into()),
        ]),
    };
    let result = obj([
        ("format", "NEX-NSL-WRITE-SHADOW-OBSERVATION".into()),
        ("schema_version", "1.0".into()),
        ("input_hash", ValueData::String(digest(&raw))),
        ("observation", observation),
    ]);
    let bytes = canonical_json(&result).map_err(|_| bad())?;
    ensure_no_credential_material(&result).map_err(|_| bad())?;
    if bytes.len() > 8_388_608 {
        return Err(bad());
    }
    output.write_all(&bytes).map_err(|_| bad())
}
#[cfg(test)]
#[path = "../tests/unit.rs"]
mod tests;
