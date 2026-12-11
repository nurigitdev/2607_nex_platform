use crate::{HResult, catalog::*, document};
use nsl_cli::runner_limits;
use nsl_contract::ToolContractCatalog;
use nsl_core::*;
use nsl_integration::{StructuredInputs, VerifiedPrincipalContext};
use nsl_runtime::*;
use std::{
    collections::BTreeMap,
    io::{Read, Write},
    net::{SocketAddr, TcpStream},
    time::Duration,
};
pub struct ReadBroker<'a> {
    pub catalog: &'a ToolContractCatalog,
    pub address: SocketAddr,
    pub nonce: &'a str,
    pub job_hash: &'a str,
    pub context_hash: &'a str,
}
fn failed() -> ToolCallError {
    ToolCallError::Provider("Platform READ broker failed".into())
}
fn value(data: &ValueData) -> Result<Value, ToolCallError> {
    Ok(match data {
        ValueData::Null => Value::Null,
        ValueData::Bool(v) => Value::Bool(*v),
        ValueData::Number(v) => Value::Int(v.clone()),
        ValueData::String(v) => Value::String(v.clone()),
        ValueData::Array(v) => Value::List(v.iter().map(value).collect::<Result<_, _>>()?),
        ValueData::Object(v) if v.get("$type").is_some_and(|v| *v != ValueData::Null) => {
            StructuredInputs::from_data(
                &ValueData::Object(BTreeMap::from([("v".into(), data.clone())])),
                runner_limits(),
            )
            .map_err(|_| failed())?
            .to_runtime()
            .remove("v")
            .ok_or_else(failed)?
        }
        ValueData::Object(v) => Value::Record(
            v.iter()
                .map(|(k, v)| Ok((k.clone(), value(v)?)))
                .collect::<Result<_, ToolCallError>>()?,
        ),
    })
}
fn object<const N: usize>(pairs: [(&str, ValueData); N]) -> ValueData {
    ValueData::Object(pairs.into_iter().map(|(k, v)| (k.into(), v)).collect())
}
async fn transfer(
    stream: &mut TcpStream,
    bytes: &mut [u8],
    write: bool,
    cancel: &CancellationSignal,
    notified: &mut bool,
) -> Result<(), ToolCallError> {
    let mut at = 0;
    while at < bytes.len() {
        if write && cancel.is_requested() {
            return Err(ToolCallError::Cancelled);
        }
        if !write && cancel.is_requested() && !*notified {
            // Explicit cancellation notification; keep waiting for the
            // provider's value/error and cleanup, as in the frozen Runtime.
            match stream.write(&[1]) {
                Ok(1) => *notified = true,
                Err(e)
                    if matches!(
                        e.kind(),
                        std::io::ErrorKind::TimedOut
                            | std::io::ErrorKind::WouldBlock
                            | std::io::ErrorKind::Interrupted
                    ) => {}
                _ => return Err(failed()),
            }
        }
        let result = if write {
            stream.write(&bytes[at..])
        } else {
            stream.read(&mut bytes[at..])
        };
        match result {
            Ok(0) => return Err(failed()),
            Ok(n) => at += n,
            Err(e)
                if matches!(
                    e.kind(),
                    std::io::ErrorKind::TimedOut
                        | std::io::ErrorKind::WouldBlock
                        | std::io::ErrorKind::Interrupted
                ) => {}
            Err(_) => return Err(failed()),
        }
        if at < bytes.len() {
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
    }
    Ok(())
}
async fn call(
    address: SocketAddr,
    raw: &[u8],
    cancel: &CancellationSignal,
) -> Result<ValueData, ToolCallError> {
    if raw.len() > 8_388_608 {
        return Err(failed());
    }
    let mut stream =
        TcpStream::connect_timeout(&address, Duration::from_millis(200)).map_err(|_| failed())?;
    stream
        .set_read_timeout(Some(Duration::from_millis(20)))
        .map_err(|_| failed())?;
    stream
        .set_write_timeout(Some(Duration::from_millis(20)))
        .map_err(|_| failed())?;
    let mut packet = (raw.len() as u32).to_be_bytes().to_vec();
    packet.extend(raw);
    let mut notified = false;
    transfer(&mut stream, &mut packet, true, cancel, &mut notified).await?;
    let mut length = [0; 4];
    transfer(&mut stream, &mut length, false, cancel, &mut notified).await?;
    let size = u32::from_be_bytes(length) as usize;
    if size == 0 || size > 8_388_608 {
        return Err(failed());
    }
    let mut out = vec![0; size];
    transfer(&mut stream, &mut out, false, cancel, &mut notified).await?;
    document(&out).map_err(|_| failed())
}
fn response<'a>(
    data: &'a ValueData,
    request: &ToolCallRequest,
) -> HResult<&'a BTreeMap<String, ValueData>> {
    let o = exact(
        data,
        &[
            "format",
            "schema_version",
            "execution_id",
            "invocation_id",
            "tool_id",
            "tool_version",
            "contract_hash",
            "value",
            "completeness",
            "error",
        ],
        &[],
    )?;
    if string(&o["format"])? != "NEX-NSL-PLATFORM-READ-RESULT"
        || string(&o["schema_version"])? != "1.0"
        || string(&o["execution_id"])? != request.execution_id
        || string(&o["invocation_id"])? != request.invocation_id
        || string(&o["tool_id"])? != request.tool_id
        || string(&o["tool_version"])? != request.tool_version
        || string(&o["contract_hash"])? != request.contract_hash
    {
        return Err(crate::bad());
    }
    Ok(o)
}
impl ToolExecutionPort for ReadBroker<'_> {
    fn execute<'a>(
        &'a self,
        r: &'a ToolCallRequest,
        cancel: CancellationSignal,
    ) -> ToolExecutionFuture<'a> {
        Box::pin(async move {
            let c = self
                .catalog
                .resolve(&r.tool_id, &r.tool_version)
                .map_err(|_| failed())?;
            if c.capability().as_str() != "READ" {
                return Err(failed());
            }
            ToolContractValidator.validate_request(r, c)?;
            let args = ValueData::Object(
                r.arguments
                    .iter()
                    .map(|(k, v)| {
                        Ok((
                            k.clone(),
                            v.value().to_data(8_388_608).map_err(|_| failed())?,
                        ))
                    })
                    .collect::<Result<_, ToolCallError>>()?,
            );
            ensure_no_credential_material(&args).map_err(|_| failed())?;
            let principal = VerifiedPrincipalContext::new(r.principal.clone())
                .map_err(|_| failed())?
                .to_data();
            let req = object([
                ("format", "NEX-NSL-PLATFORM-READ-REQUEST".into()),
                ("schema_version", "1.0".into()),
                ("session_nonce", self.nonce.into()),
                ("job_hash", self.job_hash.into()),
                ("context_projection_hash", self.context_hash.into()),
                ("execution_id", r.execution_id.as_str().into()),
                ("invocation_id", r.invocation_id.as_str().into()),
                ("node_id", r.node_id.as_str().into()),
                ("tool_id", r.tool_id.as_str().into()),
                ("tool_version", r.tool_version.as_str().into()),
                ("contract_hash", r.contract_hash.as_str().into()),
                (
                    "authorization_decision_ref",
                    r.authorization_decision_ref.as_str().into(),
                ),
                ("principal", principal),
                ("arguments", args),
            ]);
            let data = call(
                self.address,
                &canonical_json(&req).map_err(|_| failed())?,
                &cancel,
            )
            .await?;
            let o = response(&data, r).map_err(|_| failed())?;
            ensure_no_credential_material(&data).map_err(|_| failed())?;
            if o["error"] != ValueData::Null {
                let e = exact(&o["error"], &["code"], &[]).map_err(|_| failed())?;
                let code = string(&e["code"]).map_err(|_| failed())?;
                if code.is_empty()
                    || code.len() > 128
                    || !code
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b"_.:-".contains(&b))
                {
                    return Err(failed());
                }
                return Err(
                    ToolExecutionError::new(code, "Platform READ provider failed".into()).into(),
                );
            }
            let v = value(&o["value"])?;
            ToolContractValidator.validate_result_value(&v, c)?;
            let result = ToolResultEnvelope {
                invocation_id: r.invocation_id.clone(),
                tool_id: r.tool_id.clone(),
                tool_version: r.tool_version.clone(),
                presence: v.presence(),
                completeness: string(&o["completeness"])
                    .map_err(|_| failed())?
                    .parse()
                    .map_err(|_| failed())?,
                classification: c.output_classification(),
                type_info: c.output_type().clone(),
                result_hash: tool_result_hash(&v, 8_388_608)?.to_string(),
                snapshot_ref: None,
                value: v,
            };
            Ok(result)
        })
    }
}

#[cfg(test)]
#[path = "../tests/broker.rs"]
mod tests;

pub async fn authorize(
    address: SocketAddr,
    nonce: &str,
    job: &str,
    owner: &str,
    admission: &str,
) -> HResult<()> {
    let req = object([
        ("format", "NEX-NSL-LIMITED-READ-START".into()),
        ("schema_version", "1.0".into()),
        ("session_nonce", nonce.into()),
        ("job_hash", job.into()),
        ("owner_hash", owner.into()),
        ("admission_sha256", admission.into()),
    ]);
    let response = call(
        address,
        &canonical_json(&req).map_err(|_| crate::bad())?,
        &CancellationSignal::default(),
    )
    .await
    .map_err(|_| crate::bad())?;
    let o = exact(
        &response,
        &["format", "owner_hash", "job_hash", "admission_sha256"],
        &[],
    )?;
    if string(&o["format"])? != "NEX-NSL-LIMITED-READ-STARTED"
        || string(&o["owner_hash"])? != owner
        || string(&o["job_hash"])? != job
        || string(&o["admission_sha256"])? != admission
    {
        return Err(crate::bad());
    }
    Ok(())
}
