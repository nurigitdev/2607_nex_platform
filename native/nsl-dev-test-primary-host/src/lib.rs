#![forbid(unsafe_code)]
//! Admitted development/test Primary; actual native Result and lifecycle evidence.
mod broker;
mod compilation;
mod controls;
mod data;
mod lifecycle;
mod ports;
mod read_replay;
mod recording;
mod snapshots;
mod write_replay;
use data::*;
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
    sync::Arc,
};
pub type HResult<T> = Result<T, HostError>;
#[derive(Debug)]
pub struct HostError(pub &'static str);
pub fn bad() -> HostError {
    HostError("$.observation")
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
async fn execute(v: &ValueData, broker: &broker::Broker) -> HResult<ValueData> {
    let o = exact(
        v,
        &[
            "format",
            "schema_version",
            "job",
            "business_operation_id",
            "artifact",
            "package_hex",
            "catalog",
            "verification_keys",
            "trust_profile",
            "action",
            "now",
        ],
        &["compare"],
    )?;
    if text(o, "format")? != "NEX-NSL-DEV-TEST-PRIMARY-INPUT" || text(o, "schema_version")? != "1.0"
    {
        return Err(bad());
    }
    ensure_no_credential_material(v).map_err(|_| bad())?;
    let job =
        SkillExecutionJob::from_data(&o["job"], nsl_cli::runner_limits()).map_err(|_| bad())?;
    broker
        .call(
            "admit",
            obj([
                ("execution_id", job.spec().execution_id.as_str().into()),
                ("business_operation_id", o["business_operation_id"].clone()),
                ("principal", object(&o["job"])?["principal"].clone()),
                ("request_timestamp", o["now"].clone()),
            ]),
        )
        .map_err(|_| HostError("$.request.principal"))?;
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
    .map_err(|_| HostError("$.artifact.trust"))?;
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
        return Err(HostError("$.artifact.binding"));
    }
    let spec = job.spec();
    let skill = package
        .skills()
        .iter()
        .find(|m| {
            m.skill().skill_id == spec.skill_id && m.skill().skill_version == spec.skill_version
        })
        .ok_or(HostError("$.artifact.skill"))?
        .skill();
    if skill.semantic_hash.as_str() != spec.expected_semantic_hash {
        return Err(HostError("$.artifact.semantic_hash"));
    }
    let skill = Arc::new(skill.clone());
    let catalog = catalog(&o["catalog"])?;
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
        return Err(HostError("$.artifact.trust"));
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
        return Err(HostError("$.artifact.trust"));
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
    let checked_at = time(o, "now")?;
    broker
        .call(
            "artifact.admit",
            obj([
                ("skill_id", spec.skill_id.as_str().into()),
                ("skill_version", spec.skill_version.as_str().into()),
                ("semantic_hash", spec.expected_semantic_hash.as_str().into()),
                (
                    "artifact_hash",
                    ValueData::String(digest(&canonical_json(&o["artifact"]).map_err(|_| bad())?)),
                ),
                (
                    "catalog_hash",
                    ValueData::String(digest(&canonical_json(&o["catalog"]).map_err(|_| bad())?)),
                ),
                (
                    "verification_keys_hash",
                    ValueData::String(digest(
                        &canonical_json(&o["verification_keys"]).map_err(|_| bad())?,
                    )),
                ),
                (
                    "trust_profile_hash",
                    ValueData::String(digest(
                        &canonical_json(&o["trust_profile"]).map_err(|_| bad())?,
                    )),
                ),
                (
                    "package_hash",
                    ValueData::String(digest(&decode_hex(&o["package_hex"])?)),
                ),
            ]),
        )
        .map_err(|_| HostError("$.artifact.admission"))?;

    let ports = ports::Ports {
        broker,
        catalog: &catalog,
        requested: std::sync::Mutex::new(None),
        call: std::sync::Mutex::new(None),
    };
    let compare = o.get("compare").map(boolean).transpose()?.unwrap_or(false);
    let snapshots = snapshots::Store { broker };
    let capture = recording::Capture {
        delegate: &ports,
        catalog: &catalog,
        result: std::sync::Mutex::new(None),
    };
    let tracked = recording::TrackedStore {
        delegate: &snapshots,
        failed: std::sync::atomic::AtomicBool::new(false),
    };
    let recording = nsl_replay::RecordingToolExecutor::new(
        &capture,
        &catalog,
        &tracked,
        request.security_context().data_policy.clone(),
        read_replay::replay_limits(),
    );
    let observer = recording::ObservationalRecorder {
        recorder: &recording,
        capture: &capture,
        storage: &tracked,
        failed: std::sync::atomic::AtomicBool::new(false),
    };
    let executor: &dyn ToolExecutionPort = if compare { &observer } else { &ports };
    let trust = RuntimeTrustConfiguration::new(Arc::new(a), Arc::new(profile), checked_at);
    let runtime = RuntimeEngine::new(&catalog, executor, &auth, &measurements, options())
        .with_trust(trust.clone());
    let replay_request = request.clone();
    let replay_principal = request.security_context().principal.clone();
    let replay_policy = request.security_context().data_policy.clone();
    let clock = SystemRuntimeClock::default();
    let cp = CheckpointCoordinator::for_oracle(ports::checkpoint_limits());
    let action = text(o, "action")?;
    lifecycle::begin(&job, &action, broker)?;
    if action == "READ" {
        if nsl_trust::contains_write(&skill) {
            return Err(HostError("$.action.write"));
        }
        let result = runtime
            .execute(skill.clone(), request)
            .await
            .map_err(|_| HostError("$.runtime"))?;
        let evidence = if compare {
            let calls = recording
                .recorded_calls()
                .map_err(|_| HostError("$.replay.recording"))?;
            obj([(
                "read_comparison",
                if observer.failed.load(std::sync::atomic::Ordering::SeqCst) {
                    obj([
                        ("status", "ERROR".into()),
                        ("path", "$.replay.recording".into()),
                        ("calls", ValueData::Array(vec![])),
                        ("live_read_calls", ValueData::Number(0.into())),
                        ("live_write_calls", ValueData::Number(0.into())),
                    ])
                } else {
                    Box::pin(read_replay::compare(read_replay::ReadComparison {
                        calls: &calls,
                        snapshots: &snapshots,
                        catalog: &catalog,
                        trust,
                        skill,
                        request: replay_request,
                        primary: &result,
                        intent: None,
                        prefix: false,
                    }))
                    .await
                },
            )])
        } else {
            ValueData::Null
        };
        return lifecycle::finish(&job, "READ", Some(&result), evidence, broker);
    }
    if action == "SUSPEND" {
        let mut prefix = runtime
            .prepare_controlled(skill.clone(), request, &clock, &cp, limits())
            .await
            .map_err(|_| HostError("$.prefix"))?;
        let comparison = if compare {
            let calls = recording
                .recorded_calls()
                .map_err(|_| HostError("$.replay.recording"))?;
            if observer.failed.load(std::sync::atomic::Ordering::SeqCst) {
                obj([
                    ("status", "ERROR".into()),
                    ("path", "$.replay.recording".into()),
                    ("calls", ValueData::Array(vec![])),
                    ("live_read_calls", ValueData::Number(0.into())),
                    ("live_write_calls", ValueData::Number(0.into())),
                ])
            } else {
                Box::pin(read_replay::compare(read_replay::ReadComparison {
                    calls: &calls,
                    snapshots: &snapshots,
                    catalog: &catalog,
                    trust,
                    skill: skill.clone(),
                    request: replay_request,
                    primary: prefix.result(),
                    intent: prefix.intent(),
                    prefix: true,
                }))
                .await
            }
        } else {
            ValueData::Null
        };
        let Some(intent) = prefix.intent() else {
            return lifecycle::finish(
                &job,
                "SUSPEND",
                Some(prefix.result()),
                obj([("read_comparison", comparison)]),
                broker,
            );
        };
        let m = intent.metadata();
        let data = broker.call(
            "prepare",
            obj([
                ("intent", intent_view(intent)?),
                (
                    "prefix",
                    prefix
                        .result()
                        .to_data(l.max_decimal_bytes)
                        .map_err(|_| bad())?,
                ),
            ]),
        )?;
        let d = object(&data)?;
        let req = ApprovalRequest::new(ApprovalRequestSpec {
            bindings: ApprovalBindingsSpec {
                tenant_id: m.tenant_id.clone(),
                execution_id: spec.execution_id.clone(),
                business_operation_id: business_id.clone(),
                approval_id: m.approval_id.clone(),
                approval_request_id: text(d, "approval_request_id")?,
                skill_semantic_hash: m.skill_semantic_hash.clone(),
                payload_hash: m.payload_hash.clone(),
                write_intent_hash: m.write_intent_hash.clone(),
            },
            skill_id: skill.skill_id.clone(),
            skill_version: skill.skill_version.clone(),
            write_node_id: m.node_id.clone(),
            tool_id: m.tool_id.clone(),
            risk_level: RiskLevel::R3,
            message: "Protected test approval".into(),
            expires_at: Some(time(d, "expires_at")?),
            display_safe_summary: SafeApprovalSummary::new(
                &ApprovalSummaryInput::Object(BTreeMap::new()),
                ApprovalSummaryLimits {
                    max_depth: 16,
                    max_nodes: 1000,
                    max_text_bytes: 4096,
                },
            )
            .map_err(|_| bad())?,
            protected_payload_ref: None,
            data_classification: DataClassification::Internal,
        })
        .map_err(|_| bad())?;
        let ctx = prefix.context().ok_or_else(bad)?;
        let mut evidence =
            PreWriteEvidence::new(ValidationSummary::from_checks(&ctx.checks).map_err(|_| bad())?);
        evidence.runtime_preflight_passed = true;
        evidence.current_policy_allowed = true;
        evidence.tool_preconditions_passed = true;
        evidence.business_preconditions_passed = true;
        evidence.intent_binding_valid = true;
        evidence.idempotency_ready = true;
        evidence.durability_ready = true;
        evidence.trust_valid = true;
        evidence.replay_live_write_allowed = true;
        let suspended = prefix
            .suspend(
                &ApprovalSuspensionCoordinator::new(cp),
                &req,
                &ports,
                &ports,
                &evidence,
            )
            .await
            .map_err(|_| HostError("$.suspend"))?;
        return lifecycle::finish(
            &job,
            "SUSPEND",
            Some(suspended.result()),
            obj([
                ("read_comparison", comparison),
                (
                    "checkpoint",
                    suspended
                        .checkpoint()
                        .to_data(ports::checkpoint_limits())
                        .map_err(|_| bad())?,
                ),
            ]),
            broker,
        );
    }
    if action != "RESUME" {
        return Err(bad());
    }
    let data = broker.call("resume", ValueData::Null)?;
    let d = exact(
        &data,
        &[
            "approval",
            "checkpoint_version",
            "approval_id",
            "write_node_id",
            "write_intent_hash",
            "payload_hash",
            "claim_id",
            "controls",
        ],
        &[],
    )?;
    let proof = controls::approval(&d["approval"])?;
    let token = ResumeToken::new(
        spec.execution_id.clone(),
        business_id.clone(),
        integer(&d["checkpoint_version"])?,
        proof.clone(),
    )
    .map_err(|_| bad())?;
    let approval_id = text(d, "approval_id")?;
    let write_node_id = text(d, "write_node_id")?;
    let intent = text(d, "write_intent_hash")?;
    let payload = text(d, "payload_hash")?.parse().map_err(|_| bad())?;
    let claim = text(d, "claim_id")?;
    let now = time(o, "now")?;
    let resumed = ApprovalResumeCoordinator::new(cp)
        .resume(
            ApprovalResumeRequest {
                token: &token,
                skill: skill.clone(),
                request,
                approval_id: &approval_id,
                write_node_id: &write_node_id,
                current_write_intent_hash: &intent,
                current_payload_hash: &payload,
                claim_id: &claim,
            },
            &ports,
            &ports,
            &RecordedApprovalClock(now),
            &clock,
        )
        .await
        .map_err(|_| HostError("$.resume"))?;
    let c = exact(
        &d["controls"],
        &[
            "business",
            "provider",
            "trace_refs",
            "invocation_id",
            "required_until",
            "recorded_at",
            "guard_evaluated_at",
        ],
        &[],
    )?;
    let business = controls::business(&c["business"])?;
    let provider = controls::provider(&c["provider"])?;
    let traces = strings(&c["trace_refs"])?;
    let invocation = text(c, "invocation_id")?;
    // Evidence retains its actual issuer timestamps. The one-use policy port
    // re-queries current facts/revision before returning the original attestation.
    let now = time(c, "guard_evaluated_at")?;
    let observed = runtime
        .execute_approved(
            resumed,
            ControlledWriteServices {
                policy: &ports,
                idempotency: &ports,
                requested: &ports,
                provider: &ports,
                outcomes: &ports,
                verification: Some(&ports),
            },
            ControlledWriteOptions {
                now,
                required_until: time(c, "required_until")?,
                requested_at: now,
                recorded_at: now,
                invocation_id: &invocation,
                trace_refs: &traces,
                business_preconditions: &business,
                provider_evidence: &provider,
                host: ControlledHostEvidence {
                    trust_valid: true,
                    replay_live_write_allowed: true,
                    durability_ready: true,
                    idempotency_ready: true,
                },
                cancellation: WriteCancellationSignal::default(),
                limits: limits(),
            },
        )
        .await;
    let write_comparison = if compare {
        let requested = ports.requested.lock().map_err(|_| bad())?.clone();
        let call = ports.call.lock().map_err(|_| bad())?.clone();
        Box::pin(write_replay::compare(write_replay::WriteComparison {
            store: &snapshots,
            principal: &replay_principal,
            policy: &replay_policy,
            semantic: &spec.expected_semantic_hash,
            approval: &proof,
            requested: requested.as_ref(),
            call: call.as_ref(),
            outcome: observed.persisted().map(|p| p.entry().record()),
            verification: observed.verification(),
        }))
        .await
    } else {
        ValueData::Null
    };
    let evidence = obj([
        ("write_comparison", write_comparison),
        (
            "outcome",
            observed
                .persisted()
                .map(|p| p.entry().record().to_data())
                .unwrap_or(ValueData::Null),
        ),
        (
            "verification",
            observed
                .verification()
                .map(|v| v.to_data())
                .unwrap_or(ValueData::Null),
        ),
        (
            "failure_path",
            observed
                .failure()
                .map(|e| ValueData::String(e.path().into()))
                .unwrap_or(ValueData::Null),
        ),
        ("automatic_write_retries", ValueData::Number(0.into())),
    ]);
    lifecycle::finish(&job, "RESUME", observed.result(), evidence, broker)
}

pub fn evaluate(raw: &[u8], broker: &broker::Broker) -> HResult<ValueData> {
    let v = parse_json_with_limits(raw, nsl_cli::runner_limits().json).map_err(|_| bad())?;
    if canonical_json(&v).map_err(|_| bad())? != raw {
        return Err(bad());
    }
    if text(object(&v)?, "format")? == "NEX-NSL-DEV-TEST-COMPILE" {
        return compilation::compile(&v);
    }
    tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .build()
        .map_err(|_| bad())?
        .block_on(Box::pin(execute(&v, broker)))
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
    let p = std::fs::read(profile).map_err(|_| bad())?;
    let v = parse_json_with_limits(&p, nsl_cli::runner_limits().json).map_err(|_| bad())?;
    let p = exact(
        &v,
        &["mode", "input_hash", "broker_address", "session_nonce"],
        &[],
    )?;
    if text(p, "mode")? != "DEV_TEST_RUST_PRIMARY" {
        return Err(bad());
    }
    let mut raw = Vec::new();
    input
        .take(8_388_609)
        .read_to_end(&mut raw)
        .map_err(|_| bad())?;
    if raw.is_empty() || raw.len() > 8_388_608 || digest(&raw) != text(p, "input_hash")? {
        return Err(bad());
    }
    let broker = broker::Broker::new(
        &text(p, "broker_address")?,
        text(p, "session_nonce")?,
        digest(&raw),
    )?;
    let value = match evaluate(&raw, &broker) {
        Ok(v) => obj([
            ("status", "EXECUTED".into()),
            ("execution", v),
            ("path", ValueData::Null),
        ]),
        Err(e) => obj([
            ("status", "ERROR".into()),
            ("execution", ValueData::Null),
            ("path", e.0.into()),
        ]),
    };
    ensure_no_credential_material(&value).map_err(|_| bad())?;
    let bytes = canonical_json(&value).map_err(|_| bad())?;
    if bytes.len() > 8_388_608 {
        return Err(bad());
    }
    output.write_all(&bytes).map_err(|_| bad())
}
#[cfg(test)]
#[path = "../tests/unit.rs"]
mod tests;
fn integer(v: &ValueData) -> HResult<Integer> {
    if let ValueData::Number(n) = v {
        Ok(n.clone())
    } else {
        Err(bad())
    }
}

fn intent_view(intent: &WriteIntent) -> HResult<ValueData> {
    let m = intent.metadata();
    let mut o = BTreeMap::new();
    for (k, v) in [
        ("tenant_id", &m.tenant_id),
        ("business_operation_id", &m.business_operation_id),
        ("node_id", &m.node_id),
        ("tool_ref", &m.tool_ref),
        ("tool_id", &m.tool_id),
        ("approval_id", &m.approval_id),
        ("skill_semantic_hash", &m.skill_semantic_hash),
        ("payload_hash", &m.payload_hash),
        ("write_intent_hash", &m.write_intent_hash),
    ] {
        o.insert(k.into(), v.as_str().into());
    }
    o.insert(
        "canonical_arguments".into(),
        ValueData::Object(
            m.canonical_arguments
                .iter()
                .map(|(k, v)| Ok((k.clone(), envelope_data(v)?)))
                .collect::<HResult<_>>()?,
        ),
    );
    Ok(ValueData::Object(o))
}

#[cfg(test)]
#[path = "../tests/compilation.rs"]
mod compilation_tests;
