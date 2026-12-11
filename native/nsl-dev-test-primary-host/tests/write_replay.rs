use super::*;
use crate::broker::Broker;
use nsl_integration::SkillExecutionJob;
use std::{
    io::{Read, Write},
    net::TcpListener,
    thread,
};
fn fixture() -> ValueData {
    parse_json_with_limits(
        include_bytes!("../../../tests/data/r15-s01-primary/resume-0.2.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap()
}
fn principal() -> ExecutionPrincipal {
    let f = fixture();
    let f = crate::data::object(&f).unwrap();
    let frame = crate::data::object(&f["frame"]).unwrap();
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
    let b = Broker::new(&address.to_string(), "a".repeat(64), "unit".into()).unwrap();
    let result = run(&Store { broker: &b });
    worker.join().unwrap();
    result
}
#[test]
fn protected_snapshot_scope_and_typed_kind_are_required_before_replay() {
    let fixture = fixture();
    let f = crate::data::object(&fixture).unwrap();
    let rows = crate::data::array(&f["rpc"]).unwrap();
    let row = rows
        .iter()
        .find(|r| text(crate::data::object(r).unwrap(), "method").unwrap() == "snapshot.put")
        .unwrap();
    let row = crate::data::object(row).unwrap();
    let a = crate::data::object(&row["arguments"]).unwrap();
    let encoded = crate::data::object(&a["value"]).unwrap();
    let body = crate::data::object(&encoded["value"]).unwrap();
    let value = decode(&text(body, "kind").unwrap(), &body["body"]).unwrap();
    let r = crate::data::object(&row["result"]).unwrap();
    let mut reference = SnapshotRef {
        snapshot_id: text(r, "snapshot_id").unwrap(),
        tenant_id: text(r, "tenant_id").unwrap(),
        classification: DataClassification::Public,
        value_hash: text(r, "value_hash").unwrap(),
        expires_at: Some(text(r, "expires_at").unwrap()),
    };
    let p = principal();
    let b = Broker::new("127.0.0.1:1", "a".repeat(64), "unit".into()).unwrap();
    let s = Store { broker: &b };
    assert!(
        s.put_protected(&p.tenant_id, &value, DataClassification::Public, &1.into())
            .is_err()
    );
    assert!(s.get_protected(&reference, &p).is_err());
    reference.classification = DataClassification::Confidential;
    // Independently valid snapshot content can still have the wrong protected
    // kind or typed-record hash. Both must be refused after base IO verification.
    for v in [
        SnapshotValue::Nsl(Value::String("unit".into())),
        SnapshotValue::Encoded(ValueData::Null),
        SnapshotValue::Encoded(obj([("kind", "OTHER".into()), ("body", ValueData::Null)])),
        SnapshotValue::Encoded(ValueData::Object(body.clone())),
    ] {
        reference.value_hash = v.hash(nsl_cli::runner_limits().json).unwrap();
        let enc = |v: &SnapshotValue| {
            obj([
                (
                    "kind",
                    match v {
                        SnapshotValue::Nsl(_) => "NSL",
                        SnapshotValue::Encoded(_) => "ENCODED",
                    }
                    .into(),
                ),
                ("value", v.to_data(nsl_cli::runner_limits().json).unwrap()),
            ])
        };
        let response = obj([
            ("reference", reference.to_data()),
            ("value", enc(&v)),
            ("hash_material", enc(&v)),
            (
                "integrity_hash",
                v.hash(nsl_cli::runner_limits().json)
                    .unwrap()
                    .as_str()
                    .into(),
            ),
        ]);
        assert!(rpc(response, |s| s.get_protected(&reference, &p)).is_err());
    }
}
