//! Comparison snapshot IO is observational; invalid tool results still reject.
use nsl_audit::*;
use nsl_contract::ToolContractCatalog;
use nsl_core::*;
use nsl_runtime::*;
use std::sync::{
    Mutex,
    atomic::{AtomicBool, Ordering},
};

pub struct Capture<'a> {
    pub delegate: &'a dyn ToolExecutionPort,
    pub catalog: &'a ToolContractCatalog,
    pub result: Mutex<Option<ToolResultEnvelope>>,
}
impl ToolExecutionPort for Capture<'_> {
    fn execute<'a>(
        &'a self,
        r: &'a ToolCallRequest,
        c: CancellationSignal,
    ) -> ToolExecutionFuture<'a> {
        Box::pin(async move {
            let contract = self
                .catalog
                .resolve(&r.tool_id, &r.tool_version)
                .map_err(|_| ToolCallError::Provider("unknown READ contract".into()))?;
            let result = self.delegate.execute(r, c).await?;
            ToolContractValidator.validate_result_structure(Some(&result), r)?;
            ToolContractValidator.validate_result(&result, contract)?;
            ToolContractValidator
                .validate_result_hash(&result, nsl_cli::runner_limits().max_decimal_bytes)?;
            *self
                .result
                .lock()
                .map_err(|_| ToolCallError::Provider("recorder state unavailable".into()))? =
                Some(result.clone());
            Ok(result)
        })
    }
}
pub struct TrackedStore<'a> {
    pub delegate: &'a dyn SnapshotStore,
    pub failed: AtomicBool,
}
impl SnapshotStore for TrackedStore<'_> {
    fn put(
        &self,
        t: &str,
        v: &SnapshotValue,
        c: DataClassification,
        d: &Integer,
        h: Option<&SnapshotValue>,
    ) -> SnapshotResult<SnapshotRef> {
        let result = self.delegate.put(t, v, c, d, h);
        if result.is_err() {
            self.failed.store(true, Ordering::SeqCst)
        }
        result
    }
    fn get(&self, r: &SnapshotRef, p: &dyn SnapshotPrincipal) -> SnapshotResult<SnapshotValue> {
        self.delegate.get(r, p)
    }
    fn delete(&self, r: &SnapshotRef, p: &dyn SnapshotPrincipal) -> SnapshotResult<()> {
        self.delegate.delete(r, p)
    }
    fn purge_expired(&self) -> SnapshotResult<usize> {
        self.delegate.purge_expired()
    }
}
pub struct ObservationalRecorder<'a, 'b> {
    pub recorder: &'a nsl_replay::RecordingToolExecutor<'b>,
    pub capture: &'a Capture<'b>,
    pub storage: &'a TrackedStore<'b>,
    pub failed: AtomicBool,
}
impl ToolExecutionPort for ObservationalRecorder<'_, '_> {
    fn execute<'a>(
        &'a self,
        r: &'a ToolCallRequest,
        c: CancellationSignal,
    ) -> ToolExecutionFuture<'a> {
        Box::pin(async move {
            self.capture
                .result
                .lock()
                .map_err(|_| ToolCallError::Provider("recorder state unavailable".into()))?
                .take();
            self.storage.failed.store(false, Ordering::SeqCst);
            match self.recorder.execute(r, c).await {
                Ok(result) => Ok(result),
                Err(error) => {
                    if self.storage.failed.load(Ordering::SeqCst) {
                        self.failed.store(true, Ordering::SeqCst);
                        if let Some(validated) = self
                            .capture
                            .result
                            .lock()
                            .map_err(|_| {
                                ToolCallError::Provider("recorder state unavailable".into())
                            })?
                            .take()
                        {
                            return Ok(validated);
                        }
                    }
                    Err(error)
                }
            }
        })
    }
}

#[cfg(test)]
#[path = "../tests/recording.rs"]
pub(crate) mod tests;
