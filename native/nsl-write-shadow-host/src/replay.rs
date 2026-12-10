//! Recorded READs only. No socket, provider delegate or live WRITE implementation.
use crate::{HResult, bad, data::*};
use nsl_contract::*;
use nsl_core::*;
use nsl_runtime::*;
use std::{collections::BTreeMap, sync::Mutex};
pub struct ReadReplay<'a> {
    pub rows: &'a [ValueData],
    pub catalog: &'a ToolContractCatalog,
    pub state: Mutex<(usize, bool)>,
}
impl ReadReplay<'_> {
    pub fn consumed(&self) -> HResult<()> {
        let state = self.state.lock().map_err(|_| bad())?;
        if state.1 || state.0 != self.rows.len() {
            Err(bad())
        } else {
            Ok(())
        }
    }
}
impl ToolExecutionPort for ReadReplay<'_> {
    fn execute<'a>(
        &'a self,
        r: &'a ToolCallRequest,
        _: CancellationSignal,
    ) -> ToolExecutionFuture<'a> {
        Box::pin(async move {
            let error = || ToolCallError::Provider("recorded READ protocol rejected".into());
            let mut state = self.state.lock().map_err(|_| error())?;
            if state.1 {
                return Err(error());
            }
            let checked = (|| -> HResult<Result<ToolResultEnvelope, ToolCallError>> {
                let row = self.rows.get(state.0).ok_or_else(bad)?;
                let row = exact(row, &["request", "result"], &["error"])?;
                let expected = object(&row["request"])?;
                let principal = ValueData::Object(BTreeMap::from([
                    ("tenant_id".into(), r.principal.tenant_id.as_str().into()),
                    ("subject_id".into(), r.principal.subject_id.as_str().into()),
                    ("actor_type".into(), r.principal.actor_type.as_str().into()),
                    (
                        "roles".into(),
                        ValueData::Array(
                            r.principal
                                .roles
                                .iter()
                                .map(|s| s.as_str().into())
                                .collect(),
                        ),
                    ),
                    (
                        "scopes".into(),
                        ValueData::Array(
                            r.principal
                                .scopes
                                .iter()
                                .map(|s| s.as_str().into())
                                .collect(),
                        ),
                    ),
                    (
                        "auth_context_ref".into(),
                        r.principal.auth_context_ref.as_str().into(),
                    ),
                    (
                        "verification".into(),
                        r.principal.verification.as_str().into(),
                    ),
                    (
                        "on_behalf_of".into(),
                        r.principal
                            .on_behalf_of
                            .as_ref()
                            .map_or(ValueData::Null, |s| s.as_str().into()),
                    ),
                ]));
                for (k, v) in [
                    ("execution_id", &r.execution_id),
                    ("invocation_id", &r.invocation_id),
                    ("node_id", &r.node_id),
                    ("tool_id", &r.tool_id),
                    ("tool_version", &r.tool_version),
                    ("contract_hash", &r.contract_hash),
                    ("authorization_decision_ref", &r.authorization_decision_ref),
                ] {
                    if text(expected, k)? != *v {
                        return Err(bad());
                    }
                }
                if expected.get("principal") != Some(&principal) {
                    return Err(bad());
                }
                let arguments = object(expected.get("arguments").ok_or_else(bad)?)?
                    .iter()
                    .map(|(k, v)| Ok((k.clone(), envelope(v)?)))
                    .collect::<HResult<BTreeMap<_, _>>>()?;
                if arguments != r.arguments {
                    return Err(bad());
                }
                let contract = self
                    .catalog
                    .resolve(&r.tool_id, &r.tool_version)
                    .map_err(|_| bad())?;
                if contract.capability().known() != Some(ToolCapability::Read) {
                    return Err(bad());
                }
                ToolContractValidator
                    .validate_request(r, contract)
                    .map_err(|_| bad())?;
                if row.get("error").is_some_and(|e| *e != ValueData::Null) {
                    if row["result"] != ValueData::Null {
                        return Err(bad());
                    }
                    let e = exact(&row["error"], &["code", "message"], &[])?;
                    let code = text(e, "code")?;
                    let message = text(e, "message")?;
                    if code.is_empty() {
                        return Err(bad());
                    }
                    return Ok(Err(ToolCallError::Execution(ToolExecutionError::new(
                        code, message,
                    ))));
                }
                let o = object(&row["result"])?;
                let result = ToolResultEnvelope {
                    invocation_id: text(o, "invocation_id")?,
                    tool_id: text(o, "tool_id")?,
                    tool_version: text(o, "tool_version")?,
                    value: value(o.get("value").ok_or_else(bad)?)?,
                    type_info: TypeRef::from_data(o.get("type_info").ok_or_else(bad)?)
                        .map_err(|_| bad())?,
                    presence: text(o, "presence")?.parse().map_err(|_| bad())?,
                    completeness: text(o, "completeness")?.parse().map_err(|_| bad())?,
                    classification: text(o, "classification")?.parse().map_err(|_| bad())?,
                    result_hash: text(o, "result_hash")?,
                    snapshot_ref: match o.get("snapshot_ref") {
                        Some(ValueData::Null) => None,
                        Some(v) => Some(string(v)?.into()),
                        None => return Err(bad()),
                    },
                };
                ToolContractValidator
                    .validate_result_structure(Some(&result), r)
                    .map_err(|_| bad())?;
                ToolContractValidator
                    .validate_result(&result, contract)
                    .map_err(|_| bad())?;
                ToolContractValidator
                    .validate_result_hash(&result, 8_388_608)
                    .map_err(|_| bad())?;
                Ok(Ok(result))
            })();
            match checked {
                Ok(result) => {
                    state.0 += 1;
                    result
                }
                Err(_) => {
                    state.1 = true;
                    Err(error())
                }
            }
        })
    }
}
