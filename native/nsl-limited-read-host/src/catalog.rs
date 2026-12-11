// READ catalog parsing follows frozen nsl-cli config.rs at 8352c9e.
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
            &["timeout_ms", "risk", "empty_is_valid", "risk_level"],
        )?;
        // Initial bootstrap catalogs expose READ ports only. A WRITE skill is denied
        // before Runtime because this mode has no WRITE authority/evidence services.
        if string(&o["capability"])? != "READ"
            || o.get("risk_level")
                .map(string)
                .transpose()?
                .is_some_and(|v| v != "R1")
        {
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
            capability: "READ".into(),
            input_types: inputs,
            output_type: TypeRef::from_data(&o["output"]).map_err(|_| bad())?,
            required_scope: string(&o["required_scope"])?.into(),
            output_classification: string(&o["output_classification"])?
                .parse()
                .map_err(|_| bad())?,
            options: ToolContractOptions {
                risk_level: o
                    .get("risk_level")
                    .map(string)
                    .transpose()?
                    .map(str::to_owned),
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
                ..ToolContractOptions::default()
            },
        })
        .map_err(|_| bad())?;
        c.canonical_bytes().map_err(|_| bad())?;
        contracts.push(c);
    }
    ToolContractCatalog::new(contracts).map_err(|_| bad())
}
