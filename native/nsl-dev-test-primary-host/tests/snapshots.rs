use super::*;
use nsl_integration::SkillExecutionJob;
use nsl_runtime::ExecutionPrincipal;
use std::{
    io::{Read, Write},
    net::TcpListener,
    thread,
};
fn principal() -> ExecutionPrincipal {
    let row = parse_json_with_limits(
        include_bytes!("../../../tests/data/r15-s01-primary/read-0.1.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap();
    let top = object(&row).unwrap();
    let frame = object(&top["frame"]).unwrap();
    SkillExecutionJob::from_data(&frame["job"], nsl_cli::runner_limits())
        .unwrap()
        .spec()
        .principal
        .principal()
        .clone()
}
fn rpc<T>(response: ValueData, run: impl FnOnce(&Store<'_>) -> T) -> T {
    let socket = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = socket.local_addr().unwrap();
    let worker = thread::spawn(move || {
        let (mut s, _) = socket.accept().unwrap();
        let mut len = [0; 4];
        s.read_exact(&mut len).unwrap();
        let mut raw = vec![0; u32::from_be_bytes(len) as usize];
        s.read_exact(&mut raw).unwrap();
        let packet = canonical_json(&obj([
            ("request_hash", crate::digest(&raw).as_str().into()),
            ("result", response),
            ("error", ValueData::Null),
        ]))
        .unwrap();
        s.write_all(&(packet.len() as u32).to_be_bytes()).unwrap();
        s.write_all(&packet).unwrap();
    });
    let broker = Broker::new(&address.to_string(), "a".repeat(64), "unit".into()).unwrap();
    let result = run(&Store { broker: &broker });
    worker.join().unwrap();
    result
}
fn reference_for(v: &SnapshotValue) -> SnapshotRef {
    SnapshotRef {
        snapshot_id: "unit-snapshot".into(),
        tenant_id: principal().tenant_id,
        classification: DataClassification::Internal,
        value_hash: v.hash(nsl_cli::runner_limits().json).unwrap(),
        expires_at: Some("2027-01-01T00:00:00+00:00".into()),
    }
}
#[test]
fn cold_snapshot_decoders_reject_malformed_tags_and_reference_fields() {
    for v in [
        ValueData::Null,
        obj([("kind", "OTHER".into()), ("value", ValueData::Null)]),
        obj([("kind", ValueData::Bool(false)), ("value", ValueData::Null)]),
        obj([
            ("kind", "NSL".into()),
            ("value", obj([("$type", "Unknown".into())])),
        ]),
    ] {
        assert!(decode(&v).is_err());
    }
    let v = SnapshotValue::Encoded(ValueData::Bool(true));
    let r = reference_for(&v);
    for field in [
        "snapshot_id",
        "tenant_id",
        "classification",
        "value_hash",
        "expires_at",
    ] {
        let ValueData::Object(mut map) = r.to_data() else {
            unreachable!()
        };
        map.insert(field.into(), ValueData::Null);
        assert!(reference(&ValueData::Object(map)).is_err());
    }
    for (field, value) in [
        ("classification", "INVALID"),
        ("value_hash", "bad"),
        ("expires_at", "bad"),
    ] {
        let ValueData::Object(mut map) = r.to_data() else {
            unreachable!()
        };
        map.insert(field.into(), value.into());
        assert!(reference(&ValueData::Object(map)).is_err());
    }
}
#[test]
fn snapshot_put_requires_exact_response_binding_and_null_material_falls_back() {
    let v = SnapshotValue::Encoded(ValueData::Bool(true));
    let r = reference_for(&v);
    let p = principal();
    for material in [
        None,
        Some(SnapshotValue::Encoded(ValueData::Null)),
        Some(SnapshotValue::Nsl(Value::Null)),
        Some(v.clone()),
    ] {
        assert_eq!(
            rpc(r.to_data(), |s| s.put(
                &p.tenant_id,
                &v,
                DataClassification::Internal,
                &1.into(),
                material.as_ref()
            ))
            .unwrap(),
            r
        );
    }
    for (field, value) in [
        ("tenant_id", "other".to_string()),
        ("classification", "PUBLIC".to_string()),
        ("value_hash", format!("sha256:{}", "a".repeat(64))),
        ("snapshot_id", String::new()),
    ] {
        let ValueData::Object(mut map) = r.to_data() else {
            unreachable!()
        };
        map.insert(field.into(), ValueData::String(value));
        assert!(
            rpc(ValueData::Object(map), |s| s.put(
                &p.tenant_id,
                &v,
                DataClassification::Internal,
                &1.into(),
                None
            ))
            .is_err()
        );
    }
}
#[test]
fn snapshot_get_checks_envelope_reference_content_and_independent_material_hash() {
    let p = principal();
    for v in [
        SnapshotValue::Encoded(ValueData::Bool(true)),
        SnapshotValue::Nsl(Value::String("unit".into())),
    ] {
        let r = reference_for(&v);
        let correct = obj([
            ("reference", r.to_data()),
            ("value", encode(&v).unwrap()),
            ("hash_material", encode(&v).unwrap()),
            (
                "integrity_hash",
                v.hash(nsl_cli::runner_limits().json)
                    .unwrap()
                    .as_str()
                    .into(),
            ),
        ]);
        assert_eq!(rpc(correct.clone(), |s| s.get(&r, &p)).unwrap(), v);
        for (field, bad) in [
            ("reference", ValueData::Null),
            ("value", ValueData::Null),
            ("hash_material", ValueData::Null),
            ("integrity_hash", "bad".into()),
            (
                "hash_material",
                encode(&SnapshotValue::Encoded(ValueData::Null)).unwrap(),
            ),
        ] {
            let ValueData::Object(mut map) = correct.clone() else {
                unreachable!()
            };
            map.insert(field.into(), bad);
            assert!(rpc(ValueData::Object(map), |s| s.get(&r, &p)).is_err());
        }
    }
}
