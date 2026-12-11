//! Observational replay has no live ToolExecutionPort delegate.
use crate::{HResult, HostError, bad, limits, obj, options};
use nsl_audit::SnapshotStore;
use nsl_contract::ToolContractCatalog;
use nsl_core::*;
use nsl_ir::SkillObject;
use nsl_replay::*;
use nsl_runtime::*;
use nsl_write::WriteIntent;
use std::sync::Arc;

pub fn replay_limits() -> ReplayLimits {
    let l = nsl_cli::runner_limits();
    ReplayLimits {
        json: l.json,
        max_decimal_bytes: l.max_decimal_bytes,
    }
}
fn projection(result: &ExecutionResult, intent: Option<&WriteIntent>) -> HResult<ValueData> {
    Ok(obj([
        (
            "result",
            result
                .to_data(nsl_cli::runner_limits().max_decimal_bytes)
                .map_err(|_| bad())?,
        ),
        (
            "intent",
            intent
                .map(crate::intent_view)
                .transpose()?
                .unwrap_or(ValueData::Null),
        ),
    ]))
}
pub struct ReadComparison<'a> {
    pub calls: &'a [RecordedToolCall],
    pub snapshots: &'a dyn SnapshotStore,
    pub catalog: &'a ToolContractCatalog,
    pub trust: RuntimeTrustConfiguration,
    pub skill: Arc<SkillObject>,
    pub request: ExecutionRequest,
    pub primary: &'a ExecutionResult,
    pub intent: Option<&'a WriteIntent>,
    pub prefix: bool,
}
pub async fn compare(input: ReadComparison<'_>) -> ValueData {
    let ReadComparison {
        calls,
        snapshots,
        catalog,
        trust,
        skill,
        request,
        primary,
        intent,
        prefix,
    } = input;
    let result: HResult<ValueData> = Box::pin(async {
        let replay =
            ReplayToolExecutor::new(calls, snapshots, replay_limits()).with_catalog(catalog);
        let auth = StaticReadAuthorizer::default();
        let measurements = InMemoryToolMeasurementSink::default();
        let runtime =
            RuntimeEngine::new(catalog, &replay, &auth, &measurements, options()).with_trust(trust);
        let expected = projection(primary, intent)?;
        let actual = if prefix {
            let clock = SystemRuntimeClock::default();
            let cp = CheckpointCoordinator::for_oracle(crate::ports::checkpoint_limits());
            let prefix =
                Box::pin(runtime.prepare_controlled(skill, request, &clock, &cp, limits()))
                    .await
                    .map_err(|_| HostError("$.replay.runtime"))?;
            projection(prefix.result(), prefix.intent())?
        } else {
            let r = Box::pin(runtime.execute(skill, request))
                .await
                .map_err(|_| HostError("$.replay.runtime"))?;
            projection(&r, None)?
        };
        replay
            .assert_consumed()
            .map_err(|_| HostError("$.replay.calls"))?;
        if expected != actual {
            return Err(HostError("$.replay.result"));
        }
        Ok(obj([
            ("status", "MATCH".into()),
            (
                "runtime_result_hash",
                crate::digest(
                    &canonical_json(
                        &primary
                            .to_data(nsl_cli::runner_limits().max_decimal_bytes)
                            .map_err(|_| bad())?,
                    )
                    .map_err(|_| bad())?,
                )
                .as_str()
                .into(),
            ),
            (
                "primary_hash",
                crate::digest(&canonical_json(&expected).map_err(|_| bad())?)
                    .as_str()
                    .into(),
            ),
            (
                "replay_hash",
                crate::digest(&canonical_json(&actual).map_err(|_| bad())?)
                    .as_str()
                    .into(),
            ),
        ]))
    })
    .await;
    let mut report = match result {
        Ok(ValueData::Object(o)) => o,
        _ => std::collections::BTreeMap::from([
            ("status".into(), "ERROR".into()),
            ("path".into(), "$.replay.read".into()),
        ]),
    };
    report.insert(
        "calls".into(),
        ValueData::Array(calls.iter().map(RecordedToolCall::to_data).collect()),
    );
    report.insert("live_read_calls".into(), ValueData::Number(0.into()));
    report.insert("live_write_calls".into(), ValueData::Number(0.into()));
    ValueData::Object(report)
}
