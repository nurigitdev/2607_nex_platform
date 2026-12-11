//! AE-owned encrypted dev/test snapshots. Core authorizes the actual principal.
use crate::{broker::Broker, data::*, obj};
use nsl_audit::*;
use nsl_core::*;

pub struct Store<'a> {
    pub broker: &'a Broker,
}
fn failure() -> SnapshotError {
    SnapshotError::new(SnapshotErrorKind::State, "$.snapshot.port")
}
fn encode(v: &SnapshotValue) -> SnapshotResult<ValueData> {
    Ok(obj([
        (
            "kind",
            match v {
                SnapshotValue::Encoded(_) => "ENCODED",
                SnapshotValue::Nsl(_) => "NSL",
            }
            .into(),
        ),
        ("value", v.to_data(nsl_cli::runner_limits().json)?),
    ]))
}
fn decode(v: &ValueData) -> SnapshotResult<SnapshotValue> {
    let o = exact(v, &["kind", "value"], &[]).map_err(|_| failure())?;
    match text(o, "kind").map_err(|_| failure())?.as_str() {
        "ENCODED" => Ok(SnapshotValue::Encoded(o["value"].clone())),
        "NSL" => Ok(SnapshotValue::Nsl(
            value(&o["value"]).map_err(|_| failure())?,
        )),
        _ => Err(failure()),
    }
}
fn reference(v: &ValueData) -> SnapshotResult<SnapshotRef> {
    let o = exact(
        v,
        &[
            "snapshot_id",
            "tenant_id",
            "classification",
            "value_hash",
            "expires_at",
        ],
        &[],
    )
    .map_err(|_| failure())?;
    let expires = text(o, "expires_at").map_err(|_| failure())?;
    expires.parse::<SnapshotTime>().map_err(|_| failure())?;
    let hash = text(o, "value_hash").map_err(|_| failure())?;
    hash.parse::<PayloadHash>().map_err(|_| failure())?;
    Ok(SnapshotRef {
        snapshot_id: text(o, "snapshot_id").map_err(|_| failure())?,
        tenant_id: text(o, "tenant_id").map_err(|_| failure())?,
        classification: text(o, "classification")
            .and_then(|v| v.parse().map_err(|_| crate::bad()))
            .map_err(|_| failure())?,
        value_hash: hash,
        expires_at: Some(expires),
    })
}
impl SnapshotStore for Store<'_> {
    fn put(
        &self,
        tenant: &str,
        value: &SnapshotValue,
        class: DataClassification,
        retention: &Integer,
        material: Option<&SnapshotValue>,
    ) -> SnapshotResult<SnapshotRef> {
        if tenant.trim().is_empty() {
            return Err(SnapshotError::new(SnapshotErrorKind::Tenant, "$.tenant_id"));
        }
        if retention
            .as_str()
            .parse::<u32>()
            .ok()
            .filter(|v| *v > 0)
            .is_none()
        {
            return Err(SnapshotError::new(
                SnapshotErrorKind::Retention,
                "$.retention_days",
            ));
        }
        let material = material
            .filter(|m| {
                !matches!(
                    m,
                    SnapshotValue::Encoded(ValueData::Null) | SnapshotValue::Nsl(Value::Null)
                )
            })
            .unwrap_or(value);
        let hash = material.hash(nsl_cli::runner_limits().json)?;
        let result = self
            .broker
            .call(
                "snapshot.put",
                obj([
                    ("tenant_id", tenant.into()),
                    ("classification", class.as_str().into()),
                    ("retention_days", ValueData::Number(retention.clone())),
                    ("value", encode(value)?),
                    ("hash_material", encode(material)?),
                    ("value_hash", hash.as_str().into()),
                    (
                        "integrity_hash",
                        value.hash(nsl_cli::runner_limits().json)?.as_str().into(),
                    ),
                ]),
            )
            .map_err(|_| failure())?;
        let r = reference(&result)?;
        if r.tenant_id != tenant
            || r.classification != class
            || r.value_hash != hash
            || r.snapshot_id.trim().is_empty()
        {
            return Err(failure());
        }
        Ok(r)
    }
    fn get(&self, r: &SnapshotRef, p: &dyn SnapshotPrincipal) -> SnapshotResult<SnapshotValue> {
        let tenant = p.authorize_snapshot(SnapshotOperation::Read)?;
        if tenant != r.tenant_id {
            return Err(SnapshotError::new(
                SnapshotErrorKind::CrossTenant,
                "$.reference.tenant_id",
            ));
        }
        let response = self
            .broker
            .call(
                "snapshot.get",
                obj([("tenant_id", tenant.into()), ("reference", r.to_data())]),
            )
            .map_err(|_| failure())?;
        let o = exact(
            &response,
            &["reference", "value", "hash_material", "integrity_hash"],
            &[],
        )
        .map_err(|_| failure())?;
        if o["reference"] != r.to_data() {
            return Err(failure());
        }
        let v = decode(&o["value"])?;
        let m = decode(&o["hash_material"])?;
        if v.hash(nsl_cli::runner_limits().json)?
            != text(o, "integrity_hash").map_err(|_| failure())?
            || m.hash(nsl_cli::runner_limits().json)? != r.value_hash
        {
            return Err(SnapshotError::new(
                SnapshotErrorKind::Integrity,
                "$.snapshot.value",
            ));
        }
        Ok(v)
    }
    fn delete(&self, _: &SnapshotRef, p: &dyn SnapshotPrincipal) -> SnapshotResult<()> {
        p.authorize_snapshot(SnapshotOperation::Delete)?;
        Err(SnapshotError::new(
            SnapshotErrorKind::Scope,
            "$.snapshot.delete_unavailable",
        ))
    }
    fn purge_expired(&self) -> SnapshotResult<usize> {
        Err(failure())
    }
}

#[cfg(test)]
#[path = "../tests/snapshots.rs"]
mod tests;
