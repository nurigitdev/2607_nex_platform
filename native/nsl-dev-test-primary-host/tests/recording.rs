use super::*;
use crate::data::*;
use nsl_integration::SkillExecutionJob;
pub(crate) fn inputs() -> (
    ToolContractCatalog,
    ToolCallRequest,
    ToolResultEnvelope,
    DataHandlingPolicy,
) {
    let fixture = parse_json_with_limits(
        include_bytes!("../../../tests/data/r15-s01-primary/read-0.1.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap();
    let top = object(&fixture).unwrap();
    let frame = object(&top["frame"]).unwrap();
    let job = SkillExecutionJob::from_data(&frame["job"], nsl_cli::runner_limits()).unwrap();
    let rows = array(&top["rpc"]).unwrap();
    let row = rows
        .iter()
        .find(|r| text(object(r).unwrap(), "method").unwrap() == "read")
        .unwrap();
    let row = object(row).unwrap();
    let q = object(&row["arguments"]).unwrap();
    let v = object(&row["result"]).unwrap();
    let request = ToolCallRequest {
        execution_id: text(q, "execution_id").unwrap(),
        invocation_id: text(q, "invocation_id").unwrap(),
        node_id: text(q, "node_id").unwrap(),
        tool_id: text(q, "tool_id").unwrap(),
        tool_version: text(q, "tool_version").unwrap(),
        contract_hash: text(q, "contract_hash").unwrap(),
        arguments: object(&q["arguments"])
            .unwrap()
            .iter()
            .map(|(k, v)| (k.clone(), envelope(v).unwrap()))
            .collect(),
        principal: job.spec().principal.principal().clone(),
        authorization_decision_ref: "unit-authorized".into(),
    };
    let env = envelope(&v["value"]).unwrap();
    let result = ToolResultEnvelope {
        invocation_id: text(v, "invocation_id").unwrap(),
        tool_id: text(v, "tool_id").unwrap(),
        tool_version: text(v, "tool_version").unwrap(),
        value: env.value().clone(),
        type_info: env.type_ref().clone(),
        presence: env.presence(),
        completeness: env.completeness(),
        classification: env.classification(),
        result_hash: text(v, "result_hash").unwrap(),
        snapshot_ref: None,
    };
    (
        catalog(&frame["catalog"]).unwrap(),
        request,
        result,
        job.spec().data_policy.policy().clone(),
    )
}
struct Return(ToolResultEnvelope);
impl ToolExecutionPort for Return {
    fn execute<'a>(
        &'a self,
        _: &'a ToolCallRequest,
        _: CancellationSignal,
    ) -> ToolExecutionFuture<'a> {
        Box::pin(async move { Ok(self.0.clone()) })
    }
}
fn poison<T: Send>(mutex: &Mutex<T>) {
    std::thread::scope(|scope| {
        let _ = scope
            .spawn(|| {
                let _held = mutex.lock().unwrap();
                panic!("injected recorder-state failure")
            })
            .join();
    });
}
#[test]
fn unknown_contract_and_poisoned_recording_state_never_return_unvalidated_results() {
    let (catalog, request, result, policy) = inputs();
    let delegate = Return(result);
    let capture = Capture {
        delegate: &delegate,
        catalog: &catalog,
        result: Mutex::new(None),
    };
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .build()
        .unwrap();
    let mut unknown = request.clone();
    unknown.tool_id = "OTHER.TOOL".into();
    assert!(
        rt.block_on(capture.execute(&unknown, CancellationSignal::default()))
            .is_err()
    );
    poison(&capture.result);
    assert!(
        rt.block_on(capture.execute(&request, CancellationSignal::default()))
            .is_err()
    );
    let clock: SnapshotTime = "2026-12-11T00:00:00+00:00".parse().unwrap();
    let memory = DevelopmentInMemorySnapshotStore::new(
        std::sync::Arc::new(clock),
        nsl_cli::runner_limits().json,
    );
    let tracked = TrackedStore {
        delegate: &memory,
        failed: AtomicBool::new(false),
    };
    let recording = nsl_replay::RecordingToolExecutor::new(
        &capture,
        &catalog,
        &tracked,
        policy,
        crate::read_replay::replay_limits(),
    );
    let observer = ObservationalRecorder {
        recorder: &recording,
        capture: &capture,
        storage: &tracked,
        failed: AtomicBool::new(false),
    };
    assert!(
        rt.block_on(observer.execute(&request, CancellationSignal::default()))
            .is_err()
    );
    let r = tracked
        .put(
            &request.principal.tenant_id,
            &SnapshotValue::Encoded(ValueData::Bool(true)),
            DataClassification::Internal,
            &1.into(),
            None,
        )
        .unwrap();
    assert!(tracked.get(&r, &request.principal).is_ok());
    let _ = tracked.delete(&r, &request.principal);
    assert!(tracked.purge_expired().is_ok());
}
struct Evict<'a> {
    capture: &'a Capture<'a>,
    poison: bool,
}
impl SnapshotStore for Evict<'_> {
    fn put(
        &self,
        _: &str,
        _: &SnapshotValue,
        _: DataClassification,
        _: &Integer,
        _: Option<&SnapshotValue>,
    ) -> SnapshotResult<SnapshotRef> {
        if self.poison {
            poison(&self.capture.result)
        } else {
            self.capture.result.lock().unwrap().take();
        }
        Err(SnapshotError::new(
            SnapshotErrorKind::State,
            "$.unit.storage",
        ))
    }
    fn get(&self, _: &SnapshotRef, _: &dyn SnapshotPrincipal) -> SnapshotResult<SnapshotValue> {
        Err(SnapshotError::new(
            SnapshotErrorKind::State,
            "$.unit.storage",
        ))
    }
    fn delete(&self, _: &SnapshotRef, _: &dyn SnapshotPrincipal) -> SnapshotResult<()> {
        Err(SnapshotError::new(
            SnapshotErrorKind::State,
            "$.unit.storage",
        ))
    }
    fn purge_expired(&self) -> SnapshotResult<usize> {
        Ok(0)
    }
}
#[test]
fn lost_or_poisoned_validated_cache_during_snapshot_failure_cannot_fabricate_a_result() {
    for poison in [false, true] {
        let (catalog, request, result, policy) = inputs();
        let delegate = Return(result);
        let capture = Capture {
            delegate: &delegate,
            catalog: &catalog,
            result: Mutex::new(None),
        };
        let evict = Evict {
            capture: &capture,
            poison,
        };
        let tracked = TrackedStore {
            delegate: &evict,
            failed: AtomicBool::new(false),
        };
        let recording = nsl_replay::RecordingToolExecutor::new(
            &capture,
            &catalog,
            &tracked,
            policy,
            crate::read_replay::replay_limits(),
        );
        let observer = ObservationalRecorder {
            recorder: &recording,
            capture: &capture,
            storage: &tracked,
            failed: AtomicBool::new(false),
        };
        let rt = tokio::runtime::Builder::new_current_thread()
            .enable_time()
            .build()
            .unwrap();
        assert!(
            rt.block_on(observer.execute(&request, CancellationSignal::default()))
                .is_err()
        );
        assert!(observer.failed.load(Ordering::SeqCst));
    }
}
