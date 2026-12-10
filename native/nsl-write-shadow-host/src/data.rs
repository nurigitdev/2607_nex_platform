// Platform observation codec; model validation stays in frozen nsl-contract.
use crate::{HResult, bad};
use nsl_contract::*;
use nsl_core::*;
use std::collections::BTreeMap;
pub fn object(v: &ValueData) -> HResult<&BTreeMap<String, ValueData>> {
    if let ValueData::Object(o) = v {
        Ok(o)
    } else {
        Err(bad())
    }
}
pub fn exact<'a>(
    v: &'a ValueData,
    required: &[&str],
    optional: &[&str],
) -> HResult<&'a BTreeMap<String, ValueData>> {
    let o = object(v)?;
    if required.iter().any(|k| !o.contains_key(*k))
        || o.keys()
            .any(|k| !required.contains(&k.as_str()) && !optional.contains(&k.as_str()))
    {
        return Err(bad());
    }
    Ok(o)
}
pub fn string(v: &ValueData) -> HResult<&str> {
    if let ValueData::String(s) = v {
        Ok(s)
    } else {
        Err(bad())
    }
}
pub fn array(v: &ValueData) -> HResult<&[ValueData]> {
    if let ValueData::Array(a) = v {
        Ok(a)
    } else {
        Err(bad())
    }
}
pub fn boolean(v: &ValueData) -> HResult<bool> {
    if let ValueData::Bool(b) = v {
        Ok(*b)
    } else {
        Err(bad())
    }
}
pub fn catalog(v: &ValueData) -> HResult<ToolContractCatalog> {
    let o = exact(v, &["tools"], &[])?;
    let mut contracts = vec![];
    for v in array(&o["tools"])? {
        let o = exact(
            v,
            &[
                "tool_id",
                "version",
                "capability",
                "inputs",
                "output",
                "required_scope",
                "output_classification",
            ],
            &[
                "timeout_ms",
                "risk",
                "empty_is_valid",
                "operation_kind",
                "risk_level",
                "write_semantics",
            ],
        )?;
        let capability = string(&o["capability"])?;
        if !matches!(capability, "READ" | "WRITE") {
            return Err(bad());
        }
        let inputs = array(&o["inputs"])?
            .iter()
            .map(|v| {
                let o = exact(v, &["name", "type"], &[])?;
                Ok((
                    string(&o["name"])?.into(),
                    TypeRef::from_data(&o["type"]).map_err(|_| bad())?,
                ))
            })
            .collect::<HResult<_>>()?;
        let c = ToolContract::new(ToolContractSpec {
            tool_id: string(&o["tool_id"])?.into(),
            version: string(&o["version"])?.into(),
            capability: capability.into(),
            input_types: inputs,
            output_type: TypeRef::from_data(&o["output"]).map_err(|_| bad())?,
            required_scope: string(&o["required_scope"])?.into(),
            output_classification: string(&o["output_classification"])?
                .parse()
                .map_err(|_| bad())?,
            options: ToolContractOptions {
                timeout_ms: match o.get("timeout_ms") {
                    None => 30_000,
                    Some(ValueData::Number(n)) => n.as_str().parse().map_err(|_| bad())?,
                    _ => return Err(bad()),
                },
                risk: match o.get("risk") {
                    Some(v) => string(v)?.into(),
                    None => "READ_ONLY".into(),
                },
                empty_is_valid: o
                    .get("empty_is_valid")
                    .map(boolean)
                    .transpose()?
                    .unwrap_or(true),
                operation_kind: o
                    .get("operation_kind")
                    .filter(|v| **v != ValueData::Null)
                    .map(string)
                    .transpose()?
                    .map(str::to_string),
                risk_level: o
                    .get("risk_level")
                    .filter(|v| **v != ValueData::Null)
                    .map(string)
                    .transpose()?
                    .map(str::to_string),
                write_semantics: o
                    .get("write_semantics")
                    .filter(|v| **v != ValueData::Null)
                    .map(semantics)
                    .transpose()?,
            },
        })
        .map_err(|_| bad())?;
        c.canonical_bytes().map_err(|_| bad())?;
        contracts.push(c);
    }
    ToolContractCatalog::new(contracts).map_err(|_| bad())
}

pub fn semantics(v: &ValueData) -> HResult<WriteSemantics> {
    let o = exact(
        v,
        &[
            "side_effect",
            "atomicity",
            "idempotency",
            "commit",
            "approval",
            "preconditions",
        ],
        &["verification"],
    )?;
    let i = exact(
        &o["idempotency"],
        &[
            "required",
            "scope",
            "retention",
            "duplicate_behavior",
            "payload_conflict_behavior",
        ],
        &[],
    )?;
    let id = IdempotencySemantics::new(
        boolean(&i["required"])?,
        string(&i["scope"])?,
        string(&i["retention"])?,
        string(&i["duplicate_behavior"])?,
        string(&i["payload_conflict_behavior"])?,
    )
    .map_err(|_| bad())?;
    let c = exact(&o["commit"], &["confirmation"], &[])?;
    let verification = match o.get("verification").filter(|v| **v != ValueData::Null) {
        None => None,
        Some(v) => {
            let v = exact(v, &[], &["tool_id", "reference_schema", "consistency_hint"])?;
            let text = |k: &str| {
                v.get(k)
                    .filter(|v| **v != ValueData::Null)
                    .map(string)
                    .transpose()
                    .map(|v| v.map(str::to_string))
            };
            Some(
                PostWriteVerification::new(
                    text("tool_id")?,
                    v.get("reference_schema")
                        .filter(|v| **v != ValueData::Null)
                        .map(TypeRef::from_data)
                        .transpose()
                        .map_err(|_| bad())?,
                    text("consistency_hint")?,
                )
                .map_err(|_| bad())?,
            )
        }
    };
    WriteSemantics::new(WriteSemanticsSpec {
        side_effect: boolean(&o["side_effect"])?,
        atomicity: string(&o["atomicity"])?.into(),
        idempotency: Some(id),
        commit: Some(CommitSemantics::new(
            string(&c["confirmation"])?.parse().map_err(|_| bad())?,
        )),
        approval_required: boolean(&exact(&o["approval"], &["required"], &[])?["required"])?,
        preconditions_supported: boolean(
            &exact(&o["preconditions"], &["supported"], &[])?["supported"],
        )?,
        verification,
    })
    .map_err(|_| bad())
}
pub fn text(o: &BTreeMap<String, ValueData>, k: &str) -> HResult<String> {
    o.get(k)
        .ok_or_else(bad)
        .and_then(string)
        .map(str::to_string)
}
pub fn flag(o: &BTreeMap<String, ValueData>, k: &str) -> HResult<bool> {
    o.get(k).ok_or_else(bad).and_then(boolean)
}
pub fn time(o: &BTreeMap<String, ValueData>, k: &str) -> HResult<UtcInstant> {
    text(o, k)?.parse().map_err(|_| bad())
}
pub fn strings(v: &ValueData) -> HResult<Vec<String>> {
    array(v)?
        .iter()
        .map(|v| Ok(string(v)?.to_string()))
        .collect()
}
// As in R14-S02, result trees retain the enclosing transport budget.
pub fn value(data: &ValueData) -> HResult<Value> {
    Ok(match data {
        ValueData::Null => Value::Null,
        ValueData::Bool(v) => Value::Bool(*v),
        ValueData::Number(v) => Value::Int(v.clone()),
        ValueData::String(v) => Value::String(v.clone()),
        ValueData::Array(v) => Value::List(v.iter().map(value).collect::<HResult<_>>()?),
        ValueData::Object(v) if v.get("$type").is_some_and(|v| *v != ValueData::Null) => {
            nsl_integration::StructuredInputs::from_data(
                &ValueData::Object(BTreeMap::from([("v".into(), data.clone())])),
                nsl_cli::runner_limits(),
            )
            .map_err(|_| bad())?
            .to_runtime()
            .remove("v")
            .ok_or_else(bad)?
        }
        ValueData::Object(v) => Value::Record(
            v.iter()
                .map(|(k, v)| Ok((k.clone(), value(v)?)))
                .collect::<HResult<_>>()?,
        ),
    })
}

pub fn envelope(v: &ValueData) -> HResult<ValueEnvelope> {
    let o = exact(
        v,
        &[
            "value",
            "type",
            "presence",
            "completeness",
            "classification",
            "provenance_refs",
        ],
        &[],
    )?;
    Ok(ValueEnvelope::new(
        value(&o["value"])?,
        TypeRef::from_data(&o["type"]).map_err(|_| bad())?,
        text(o, "presence")?.parse().map_err(|_| bad())?,
        text(o, "completeness")?.parse().map_err(|_| bad())?,
        text(o, "classification")?.parse().map_err(|_| bad())?,
        strings(&o["provenance_refs"])?,
    ))
}
pub fn envelope_data(v: &ValueEnvelope) -> HResult<ValueData> {
    Ok(ValueData::Object(BTreeMap::from([
        (
            "value".into(),
            v.value().to_data(8_388_608).map_err(|_| bad())?,
        ),
        ("type".into(), v.type_ref().to_data().map_err(|_| bad())?),
        ("presence".into(), v.presence().as_str().into()),
        ("completeness".into(), v.completeness().as_str().into()),
        ("classification".into(), v.classification().as_str().into()),
        (
            "provenance_refs".into(),
            ValueData::Array(
                v.provenance_refs()
                    .iter()
                    .map(|s| s.as_str().into())
                    .collect(),
            ),
        ),
    ])))
}
