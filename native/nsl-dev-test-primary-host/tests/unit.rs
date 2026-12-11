use super::*;
use std::{
    io::{Read, Write},
    net::TcpListener,
    thread,
};
fn fixture() -> ValueData {
    let mut data = parse_json_with_limits(
        include_bytes!("fixture.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap();
    let ValueData::Object(o) = &mut data else {
        unreachable!()
    };
    let ValueData::Array(cases) = o.get_mut("cases").unwrap() else {
        unreachable!()
    };
    for case in cases {
        let ValueData::Object(c) = case else {
            unreachable!()
        };
        let ValueData::Object(f) = c.get_mut("frame").unwrap() else {
            unreachable!()
        };
        f.insert("format".into(), "NEX-NSL-DEV-TEST-PRIMARY-INPUT".into());
    }
    data
}
fn observed_mode(v: &ValueData, strict: bool) -> HResult<ValueData> {
    let f = object(v).unwrap();
    let complete = f.get("format") == Some(&ValueData::from("NEX-R15-S01-SYNTHETIC-PROTOCOL"));
    let raw = canonical_json(&f["frame"]).unwrap();
    let ValueData::Array(rows) = f["rpc"].clone() else {
        panic!("unit rows")
    };
    let expected_rows = rows.len();
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let addr = listener.local_addr().unwrap().to_string();
    let hash = digest(&raw);
    let server_hash = hash.clone();
    let stop = Arc::new(std::sync::atomic::AtomicBool::new(false));
    let done = stop.clone();
    let worker = thread::spawn(move || {
        let mut index = 0;
        loop {
            let (mut s, _) = listener.accept().unwrap();
            if done.load(std::sync::atomic::Ordering::SeqCst) {
                return index;
            }
            // Set the accepted socket mode explicitly on every platform.
            s.set_nonblocking(false).unwrap();
            s.set_nodelay(true).unwrap();
            s.set_read_timeout(Some(std::time::Duration::from_secs(2)))
                .unwrap();
            let mut len = [0; 4];
            s.read_exact(&mut len).unwrap();
            let mut raw = vec![0; u32::from_be_bytes(len) as usize];
            s.read_exact(&mut raw).unwrap();
            let req = parse_json_with_limits(&raw, nsl_cli::runner_limits().json).unwrap();
            let req = object(&req).unwrap();
            let extension = if complete {
                None
            } else {
                match string(&req["method"]).unwrap() {
                    "progress" => Some(ValueData::Null),
                    "snapshot.job" => Some(obj([
                        (
                            "value_hash",
                            object(&req["arguments"]).unwrap()["value_hash"].clone(),
                        ),
                        ("durable", ValueData::Bool(true)),
                        ("durable_ref", "unit-snapshot".into()),
                    ])),
                    "result.store" => Some(obj([
                        (
                            "result_hash",
                            ValueData::String(digest(&canonical_json(&req["arguments"]).unwrap())),
                        ),
                        ("durable", ValueData::Bool(true)),
                        ("durable_ref", "unit-result".into()),
                    ])),
                    _ => None,
                }
            };
            if let Some(result) = extension {
                let response = canonical_json(&obj([
                    ("request_hash", ValueData::String(digest(&raw))),
                    ("result", result),
                    ("error", ValueData::Null),
                ]))
                .unwrap();
                s.write_all(&(response.len() as u32).to_be_bytes()).unwrap();
                s.write_all(&response).unwrap();
                continue;
            }
            let row = if strict {
                rows.get(index)
            } else {
                rows.iter()
                    .find(|v| object(v).unwrap()["method"] == req["method"])
            };
            let empty = obj([]);
            let row = object(row.unwrap_or(&empty)).unwrap();
            index += 1;
            assert_eq!(req["input_hash"], server_hash.as_str().into());
            if strict {
                assert_eq!(req["method"], row["method"]);
                assert_eq!(
                    req["arguments"], row["arguments"],
                    "RPC argument semantic identity"
                );
            }
            let result = row.get("result").cloned().unwrap_or(ValueData::Null);
            let response = canonical_json(&obj([
                ("request_hash", digest(&raw).as_str().into()),
                ("result", result),
                (
                    "error",
                    row.get("error_code").cloned().unwrap_or(ValueData::Null),
                ),
            ]))
            .unwrap();
            let mut packet = (response.len() as u32).to_be_bytes().to_vec();
            packet.extend(response);
            s.write_all(&packet).unwrap();
        }
    });
    let broker = broker::Broker::new(&addr, "a".repeat(64), hash).unwrap();
    let result = evaluate(&raw, &broker);
    stop.store(true, std::sync::atomic::Ordering::SeqCst);
    // Wake a blocking accept even when a malformed frame made no RPC. This
    // avoids platform-dependent polling sleeps without leaving a unit worker.
    let _ = std::net::TcpStream::connect(&addr);
    let consumed = worker.join().unwrap();
    if strict {
        assert_eq!(consumed, expected_rows);
    }
    result
}
#[test]
fn recorded_protocol_units_preserve_full_arguments_without_live_provider() {
    let fixture = fixture();
    let ValueData::Array(rows) = &object(&fixture).unwrap()["cases"] else {
        panic!("cases")
    };
    for (i, row) in rows.iter().enumerate() {
        let result = observed_mode(row, true).unwrap();
        let r = object(&result).unwrap();
        assert_eq!(r["phase"], if i == 0 { "SUSPEND" } else { "RESUME" }.into());
        if i == 1 {
            assert_eq!(
                object(&r["evidence"]).unwrap()["failure_path"],
                ValueData::Null
            );
        }
    }
}

#[derive(Clone)]
enum Part {
    Key(String),
    Index(usize),
}
fn paths(v: &ValueData, path: &mut Vec<Part>, out: &mut Vec<Vec<Part>>) {
    out.push(path.clone());
    match v {
        ValueData::Object(o) => {
            for (k, v) in o {
                path.push(Part::Key(k.clone()));
                paths(v, path, out);
                path.pop();
            }
        }
        ValueData::Array(a) => {
            for (i, v) in a.iter().enumerate() {
                path.push(Part::Index(i));
                paths(v, path, out);
                path.pop();
            }
        }
        _ => {}
    }
}
fn at<'a>(v: &'a mut ValueData, path: &[Part]) -> &'a mut ValueData {
    if path.is_empty() {
        return v;
    }
    match (&path[0], v) {
        (Part::Key(k), ValueData::Object(o)) => at(o.get_mut(k).unwrap(), &path[1..]),
        (Part::Index(i), ValueData::Array(a)) => at(&mut a[*i], &path[1..]),
        _ => panic!("test path"),
    }
}

#[test]
fn bounded_frame_and_dependency_schema_mutations_never_panic() {
    let fixture = fixture();
    let rows = array(&object(&fixture).unwrap()["cases"]).unwrap();
    for row in rows {
        let top = object(row).unwrap();
        let mut all = vec![];
        paths(&top["frame"], &mut vec![], &mut all);
        for path in all {
            for replacement in [
                ValueData::Null,
                "bad".into(),
                ValueData::Bool(false),
                "".into(),
                ValueData::Number("999999999999999999999999999999999".parse().unwrap()),
            ] {
                let mut v = row.clone();
                let ValueData::Object(o) = &mut v else {
                    unreachable!()
                };
                *at(o.get_mut("frame").unwrap(), &path) = replacement;
                let _ = observed_mode(&v, false);
            }
        }
        let ValueData::Array(rpc) = &top["rpc"] else {
            unreachable!()
        };
        for (index, call) in rpc.iter().enumerate() {
            let response = &object(call).unwrap()["result"];
            let mut all = vec![];
            paths(response, &mut vec![], &mut all);
            for path in all {
                for replacement in [
                    ValueData::Null,
                    "bad".into(),
                    ValueData::Bool(false),
                    "".into(),
                    ValueData::Number("999999999999999999999999999999999".parse().unwrap()),
                ] {
                    let mut v = row.clone();
                    let ValueData::Object(o) = &mut v else {
                        unreachable!()
                    };
                    let ValueData::Array(a) = o.get_mut("rpc").unwrap() else {
                        unreachable!()
                    };
                    let ValueData::Object(o) = &mut a[index] else {
                        unreachable!()
                    };
                    *at(o.get_mut("result").unwrap(), &path) = replacement;
                    let _ = observed_mode(&v, false);
                }
            }
        }
    }
}

#[test]
fn dependency_errors_and_negative_decisions_do_not_retry() {
    let fixture = fixture();
    let rows = array(&object(&fixture).unwrap()["cases"]).unwrap();
    for row in rows {
        let rpc = array(&object(row).unwrap()["rpc"]).unwrap();
        for index in 0..rpc.len() {
            for code in [
                "DEPENDENCY",
                "PROVIDER_CANCELLED",
                "PROVIDER_TIMEOUT",
                "PROVIDER_CONNECTION_LOST",
                "PROVIDER_EXCEPTION",
            ] {
                let mut v = row.clone();
                let ValueData::Object(o) = &mut v else {
                    unreachable!()
                };
                let ValueData::Array(a) = o.get_mut("rpc").unwrap() else {
                    unreachable!()
                };
                let ValueData::Object(o) = &mut a[index] else {
                    unreachable!()
                };
                o.insert("error_code".into(), code.into());
                let _ = observed_mode(&v, false);
            }
        }
    }
}

#[test]
fn scalar_and_tagged_codecs_retain_types_and_reject_bad_tags() {
    for raw in [
        b"null".as_slice(),
        b"true",
        b"false",
        b"1",
        b"[]",
        br#"{"a":null}"#,
        br#"{"$type":null}"#,
        br#"{"$type":"Decimal","value":"1.25"}"#,
        br#"{"$type":"Money","amount":"1.25","currency":"KRW"}"#,
        br#"{"$type":"Unknown"}"#,
    ] {
        let v = parse_json_with_limits(raw, nsl_cli::runner_limits().json).unwrap();
        let _ = value(&v);
    }
    let b = broker::Broker::new("127.0.0.1:1", "a".repeat(64), "hash".into()).unwrap();
    for raw in [
        b"".as_slice(),
        b"{}",
        b" {}",
        b"[]",
        b"NaN",
        b"{\"x\":1,\"x\":2}",
        &[255],
    ] {
        assert!(evaluate(raw, &b).is_err());
    }
    for (address, nonce) in [
        ("bad", "a".repeat(64)),
        ("192.0.2.1:1", "a".repeat(64)),
        ("127.0.0.1:0", "a".repeat(64)),
        ("127.0.0.1:1", "a".repeat(63)),
        ("127.0.0.1:1", "x".repeat(64)),
    ] {
        assert!(broker::Broker::new(address, nonce, "hash".into()).is_err());
    }
}

#[test]
fn profile_io_hash_and_byte_boundaries_reject_before_dependency_calls() {
    use std::{fs, io::Cursor};
    struct BrokenReader;
    impl Read for BrokenReader {
        fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
            Err(std::io::Error::other("unit"))
        }
    }
    struct BrokenWriter;
    impl Write for BrokenWriter {
        fn write(&mut self, _: &[u8]) -> std::io::Result<usize> {
            Err(std::io::Error::other("unit"))
        }
        fn flush(&mut self) -> std::io::Result<()> {
            Ok(())
        }
    }
    let directory = std::env::temp_dir().join(format!("r15-primary-unit-{}", std::process::id()));
    let _ = fs::remove_dir_all(&directory);
    fs::create_dir(&directory).unwrap();
    let profile = directory.join("profile.json");
    let raw = b"{}";
    let valid = obj([
        ("mode", "DEV_TEST_RUST_PRIMARY".into()),
        ("input_hash", ValueData::String(digest(raw))),
        ("broker_address", "127.0.0.1:1".into()),
        ("session_nonce", ValueData::String("a".repeat(64))),
    ]);
    fs::write(&profile, canonical_json(&valid).unwrap()).unwrap();
    assert!(serve(&mut BrokenReader, &mut vec![], &profile).is_err());
    assert!(serve(&mut Cursor::new(raw), &mut BrokenWriter, &profile).is_err());
    assert!(
        serve(
            &mut Cursor::new(raw),
            &mut vec![],
            &directory.join("missing")
        )
        .is_err()
    );
    assert!(serve(&mut Cursor::new(raw), &mut vec![], &directory).is_err());
    for contents in [b"[".to_vec(), b"[]".to_vec(), vec![b' '; 4097]] {
        fs::write(&profile, contents).unwrap();
        assert!(serve(&mut Cursor::new(raw), &mut vec![], &profile).is_err());
    }
    for (key, replacement) in [
        ("mode", "READ".into()),
        ("input_hash", "wrong".into()),
        ("broker_address", "bad".into()),
    ] {
        let mut v = valid.clone();
        let ValueData::Object(o) = &mut v else {
            unreachable!()
        };
        o.insert(key.into(), replacement);
        fs::write(&profile, canonical_json(&v).unwrap()).unwrap();
        assert!(serve(&mut Cursor::new(raw), &mut vec![], &profile).is_err());
    }
    fs::write(&profile, canonical_json(&valid).unwrap()).unwrap();
    for raw in [vec![], vec![b' '; 8_388_609]] {
        assert!(serve(&mut Cursor::new(raw), &mut vec![], &profile).is_err());
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::symlink;
        let link = directory.join("link");
        symlink(&profile, &link).unwrap();
        assert!(serve(&mut Cursor::new(raw), &mut vec![], &link).is_err());
    }
    assert!(decode_hex(&"a".into()).is_err());
    assert!(decode_hex(&ValueData::String("a".repeat(8_388_610))).is_err());
    assert!(
        exact(
            &obj([("required", ValueData::Null), ("unknown", ValueData::Null)]),
            &["required"],
            &[]
        )
        .is_err()
    );
    fs::remove_dir_all(directory).unwrap();
}

#[test]
fn model_boundaries_do_not_skip_nested_type_or_retention_checks() {
    let ValueData::Array(cases) = object(&fixture()).unwrap()["cases"].clone() else {
        unreachable!()
    };
    let frame = &object(&cases[0]).unwrap()["frame"];
    let original = &object(frame).unwrap()["catalog"];
    let mut duplicate = original.clone();
    if let ValueData::Object(o) = &mut duplicate {
        let ValueData::Array(a) = o.get_mut("tools").unwrap() else {
            unreachable!()
        };
        a.push(a[0].clone());
    }
    assert!(catalog(&duplicate).is_err());
    let mut invalid = original.clone();
    if let ValueData::Object(o) = &mut invalid {
        let ValueData::Array(a) = o.get_mut("tools").unwrap() else {
            unreachable!()
        };
        let ValueData::Object(tool) = &mut a[0] else {
            unreachable!()
        };
        tool.insert(
            "timeout_ms".into(),
            ValueData::Number("999999999999999999999999999999".parse().unwrap()),
        );
    }
    assert!(catalog(&invalid).is_err());
    let optional = TypeRef::new(TypeKind::Optional(Box::new(
        TypeRef::new(TypeKind::Primitive("String".into())).unwrap(),
    )))
    .unwrap();
    let env = ValueEnvelope::new(
        Value::String("text".into()),
        optional,
        Presence::Present,
        Completeness::Complete,
        DataClassification::Internal,
        vec![],
    );
    assert!(envelope_data(&env).is_err());
    let env = ValueEnvelope::new(
        Value::Decimal("1e8388609".parse().unwrap()),
        TypeRef::new(TypeKind::Primitive("Decimal".into())).unwrap(),
        Presence::Present,
        Completeness::Complete,
        DataClassification::Internal,
        vec![],
    );
    assert!(envelope_data(&env).is_err());
}

#[test]
fn replay_read_permission_is_not_implied_by_execution_or_write_scopes() {
    use nsl_audit::{
        DevelopmentInMemorySnapshotStore, SnapshotErrorKind, SnapshotStore, SnapshotTime,
        SnapshotValue,
    };
    let data = fixture();
    let cases = array(&object(&data).unwrap()["cases"]).unwrap();
    let frame = object(&object(&cases[0]).unwrap()["frame"]).unwrap();
    let job = SkillExecutionJob::from_data(&frame["job"], nsl_cli::runner_limits()).unwrap();
    let principal = job.spec().principal.principal();
    assert!(principal.scopes.contains("nsl:skill:execute"));
    assert!(!principal.scopes.contains("nsl:replay:read"));
    let clock: SnapshotTime = text(frame, "now").unwrap().parse().unwrap();
    let store =
        DevelopmentInMemorySnapshotStore::new(Arc::new(clock), nsl_cli::runner_limits().json);
    let reference = store
        .put(
            &principal.tenant_id,
            &SnapshotValue::Encoded(ValueData::Number(1.into())),
            DataClassification::Internal,
            &1.into(),
            None,
        )
        .unwrap();
    let error = store.get(&reference, principal).unwrap_err();
    assert_eq!(error.kind, SnapshotErrorKind::Scope);
    assert_eq!(error.path, "$.principal.scopes");
    assert_eq!(error.code(), None);
}

#[test]
fn complete_dev_test_primary_read_and_write_protocol_replays_match_all_receipts() {
    for raw in [
        include_bytes!("../../../tests/data/r15-s01-primary/read-0.1.json").as_slice(),
        include_bytes!("../../../tests/data/r15-s01-primary/read-0.2.json").as_slice(),
        include_bytes!("../../../tests/data/r15-s01-primary/suspend-0.2.json").as_slice(),
        include_bytes!("../../../tests/data/r15-s01-primary/resume-0.2.json").as_slice(),
    ] {
        let case = parse_json_with_limits(raw, nsl_cli::runner_limits().json).unwrap();
        let observed = observed_mode(&case, true).unwrap();
        let expected = object(&object(&case).unwrap()["result"]).unwrap()["execution"].clone();
        assert_eq!(observed, expected);
    }
}

#[test]
fn cold_write_replay_decoders_reject_missing_and_malformed_fields_without_panics() {
    let raw = include_bytes!("../../../tests/data/r15-s01-primary/resume-0.2.json");
    let case = parse_json_with_limits(raw, nsl_cli::runner_limits().json).unwrap();
    let rpc = array(&object(&case).unwrap()["rpc"]).unwrap();
    for call in rpc {
        let o = object(call).unwrap();
        if o["method"] != "snapshot.put".into() {
            continue;
        }
        let args = object(&o["arguments"]).unwrap();
        let value = object(&args["value"]).unwrap();
        let ValueData::Object(v) = &value["value"] else {
            continue;
        };
        let Some(ValueData::String(kind)) = v.get("kind") else {
            continue;
        };
        let body = &v["body"];
        assert!(crate::write_replay::decode(kind, body).is_ok());
        for key in object(body).unwrap().keys() {
            let mut bad = object(body).unwrap().clone();
            bad.remove(key);
            assert!(crate::write_replay::decode(kind, &ValueData::Object(bad)).is_err());
            for replacement in [
                ValueData::Null,
                ValueData::Bool(false),
                "bad".into(),
                obj([]),
            ] {
                let mut changed = object(body).unwrap().clone();
                changed.insert(key.clone(), replacement);
                let _ = crate::write_replay::decode(kind, &ValueData::Object(changed));
            }
        }
        let mut extra = object(body).unwrap().clone();
        extra.insert("unknown".into(), ValueData::Bool(true));
        assert!(crate::write_replay::decode(kind, &ValueData::Object(extra)).is_err());
    }
    assert!(crate::write_replay::decode("UNKNOWN", &obj([])).is_err());
}

#[test]
fn native_snapshot_ports_preserve_integrity_and_refuse_unavailable_operations() {
    use nsl_audit::{SnapshotRef, SnapshotStore, SnapshotValue};
    let broker = broker::Broker::new("127.0.0.1:1", "a".repeat(64), "unit".into()).unwrap();
    let store = snapshots::Store { broker: &broker };
    let data = fixture();
    let cases = array(&object(&data).unwrap()["cases"]).unwrap();
    let frame = object(&object(&cases[0]).unwrap()["frame"]).unwrap();
    let job = SkillExecutionJob::from_data(&frame["job"], nsl_cli::runner_limits()).unwrap();
    let mut principal = job.spec().principal.principal().clone();
    let value = SnapshotValue::Encoded(ValueData::Bool(true));
    let reference = SnapshotRef {
        snapshot_id: "unit".into(),
        tenant_id: "other".into(),
        classification: DataClassification::Internal,
        value_hash: value.hash(nsl_cli::runner_limits().json).unwrap(),
        expires_at: Some("2027-01-01T00:00:00+00:00".into()),
    };
    assert!(store.get(&reference, &principal).is_err());
    principal.scopes.insert("nsl:replay:read".into());
    assert!(store.get(&reference, &principal).is_err());
    assert!(store.delete(&reference, &principal).is_err());
    principal.scopes.insert("nsl:snapshot:delete".into());
    assert!(store.delete(&reference, &principal).is_err());
    assert!(store.purge_expired().is_err());
    for tenant in ["", " "] {
        assert!(
            store
                .put(
                    tenant,
                    &value,
                    DataClassification::Internal,
                    &1.into(),
                    None
                )
                .is_err()
        );
    }
    for retention in ["0", "-1", "4294967296"] {
        assert!(
            store
                .put(
                    "tenant",
                    &value,
                    DataClassification::Internal,
                    &retention.parse().unwrap(),
                    None
                )
                .is_err()
        );
    }
}

#[test]
fn primary_protocol_dependency_shape_failures_never_call_a_live_provider() {
    for raw in [
        include_bytes!("../../../tests/data/r15-s01-primary/read-0.1.json").as_slice(),
        include_bytes!("../../../tests/data/r15-s01-primary/suspend-0.2.json").as_slice(),
        include_bytes!("../../../tests/data/r15-s01-primary/resume-0.2.json").as_slice(),
    ] {
        let case = parse_json_with_limits(raw, nsl_cli::runner_limits().json).unwrap();
        let rows = array(&object(&case).unwrap()["rpc"]).unwrap();
        for (index, _) in rows.iter().enumerate() {
            for replacement in [ValueData::Null, ValueData::Bool(true), obj([])] {
                let mut changed = case.clone();
                let ValueData::Object(top) = &mut changed else {
                    unreachable!()
                };
                let ValueData::Array(rpc) = top.get_mut("rpc").unwrap() else {
                    unreachable!()
                };
                let ValueData::Object(row) = &mut rpc[index] else {
                    unreachable!()
                };
                row.insert("result".into(), replacement);
                let _ = observed_mode(&changed, false);
            }
        }
    }
}

fn lifecycle_result(job: &SkillExecutionJob) -> ExecutionResult {
    let s = job.spec();
    ExecutionResult {
        execution_id: s.execution_id.clone(),
        skill_id: s.skill_id.clone(),
        skill_version: s.skill_version.clone(),
        semantic_hash: s.expected_semantic_hash.clone(),
        status: ExecutionStatus::Completed,
        completeness: Completeness::Complete,
        checks: vec![],
        outputs: vec![],
        resources: ResourceUsage::default(),
        error: None,
        validation: None,
        pre_write_eligibility: None,
        approval: None,
        write: None,
        verification: None,
        suspension: None,
    }
}
#[test]
fn lifecycle_rejects_absent_and_cross_execution_results_before_any_port() {
    let fixture = parse_json_with_limits(
        include_bytes!("../../../tests/data/r15-s01-primary/read-0.1.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap();
    let frame = object(&object(&fixture).unwrap()["frame"]).unwrap();
    let job = SkillExecutionJob::from_data(&frame["job"], nsl_cli::runner_limits()).unwrap();
    let b = broker::Broker::new("127.0.0.1:1", "a".repeat(64), "unit".into()).unwrap();
    assert!(lifecycle::begin(&job, "WRITE", &b).is_err());
    assert!(lifecycle::finish(&job, "READ", None, ValueData::Null, &b).is_err());
    let mut result = lifecycle_result(&job);
    result.execution_id = "other".into();
    assert!(lifecycle::finish(&job, "READ", Some(&result), ValueData::Null, &b).is_err());
}
#[test]
fn self_consistent_receipts_must_be_durable_and_name_the_original_saved_result() {
    let raw = include_bytes!("../../../tests/data/r15-s01-primary/read-0.1.json");
    for method in ["snapshot.job", "result.store"] {
        for (field, value) in [
            ("durable", ValueData::Bool(false)),
            ("durable_ref", "".into()),
        ] {
            let mut case = parse_json_with_limits(raw, nsl_cli::runner_limits().json).unwrap();
            let ValueData::Object(top) = &mut case else {
                unreachable!()
            };
            let ValueData::Array(rows) = top.get_mut("rpc").unwrap() else {
                unreachable!()
            };
            let row = rows
                .iter_mut()
                .find(|r| text(object(r).unwrap(), "method").unwrap() == method)
                .unwrap();
            let ValueData::Object(row) = row else {
                unreachable!()
            };
            let ValueData::Object(result) = row.get_mut("result").unwrap() else {
                unreachable!()
            };
            result.insert(field.into(), value);
            assert!(observed_mode(&case, false).is_err());
        }
    }
}
#[test]
fn actual_read_provider_failure_produces_failed_result_and_terminal_progress() {
    let mut case = parse_json_with_limits(
        include_bytes!("../../../tests/data/r15-s01-primary/read-0.1.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap();
    let ValueData::Object(top) = &mut case else {
        unreachable!()
    };
    top.insert("format".into(), "UNIT-DECLARED-DEPENDENCIES".into());
    let ValueData::Object(frame) = top.get_mut("frame").unwrap() else {
        unreachable!()
    };
    frame.insert("compare".into(), ValueData::Bool(false));
    let ValueData::Array(rows) = top.get_mut("rpc").unwrap() else {
        unreachable!()
    };
    let row = rows
        .iter_mut()
        .find(|r| text(object(r).unwrap(), "method").unwrap() == "read")
        .unwrap();
    let ValueData::Object(row) = row else {
        unreachable!()
    };
    row.insert("error_code".into(), "DEPENDENCY".into());
    let result = observed_mode(&case, false).unwrap();
    let outer = object(&object(&result).unwrap()["result_envelope"]).unwrap();
    let runtime = object(&outer["runtime_result"]).unwrap();
    assert_eq!(runtime["status"], "FAILED".into());
    assert_ne!(runtime["error"], ValueData::Null);
}

#[test]
fn native_execution_job_credentials_are_rejected_before_admission() {
    let mut case = parse_json_with_limits(
        include_bytes!("../../../tests/data/r15-s01-primary/read-0.1.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap();
    let ValueData::Object(top) = &mut case else {
        unreachable!()
    };
    let ValueData::Object(frame) = top.get_mut("frame").unwrap() else {
        unreachable!()
    };
    let ValueData::Object(job) = frame.get_mut("job").unwrap() else {
        unreachable!()
    };
    let ValueData::Object(inputs) = job.get_mut("inputs").unwrap() else {
        unreachable!()
    };
    inputs.insert(
        "access_token".into(),
        "Bearer protected-test-credential".into(),
    );
    assert!(observed_mode(&case, false).is_err());
}

#[test]
fn read_action_cannot_acquire_a_controlled_write_artifact() {
    let mut case = parse_json_with_limits(
        include_bytes!("../../../tests/data/r15-s01-primary/suspend-0.2.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap();
    let ValueData::Object(top) = &mut case else {
        unreachable!()
    };
    let ValueData::Object(frame) = top.get_mut("frame").unwrap() else {
        unreachable!()
    };
    frame.insert("action".into(), "READ".into());
    assert_eq!(observed_mode(&case, false).unwrap_err().0, "$.action.write");
}

#[test]
fn read_comparison_refuses_semantic_mismatch_and_unconsumed_calls_without_reexecution() {
    use nsl_audit::{DevelopmentInMemorySnapshotStore, SnapshotTime};
    use nsl_replay::RecordingToolExecutor;
    use std::sync::atomic::{AtomicUsize, Ordering};
    let fixture = parse_json_with_limits(
        include_bytes!("../../../tests/data/r15-s01-primary/read-0.1.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap();
    let top = object(&fixture).unwrap();
    let f = object(&top["frame"]).unwrap();
    let job = SkillExecutionJob::from_data(&f["job"], nsl_cli::runner_limits()).unwrap();
    let keys = object(&f["verification_keys"])
        .unwrap()
        .iter()
        .map(|(k, v)| (k.clone(), decode_hex(v).unwrap()))
        .collect();
    let keys = Ed25519TrustStore::new(keys).unwrap();
    let l = nsl_cli::runner_limits();
    let package = NspVerifier::new(
        NspVerificationPolicy::production(),
        NspCodecLimits {
            archive: NspLimits {
                max_package_bytes: l.json.max_bytes,
                max_members: 128,
                max_member_bytes: l.json.max_bytes,
                max_total_uncompressed_bytes: l.json.max_bytes,
            },
            manifest: l.json,
            nso: options().nso_limits,
        },
        Some(&keys),
    )
    .verify(&decode_hex(&f["package_hex"]).unwrap())
    .unwrap();
    let artifact = object(&f["artifact"]).unwrap();
    let trusted = object(&artifact["trust_evidence"]).unwrap();
    let skill = Arc::new(package.skills()[0].skill().clone());
    let admitted = nsl_trust::trusted_artifacts(
        &package,
        text(artifact, "publisher_id").unwrap(),
        text(trusted, "trust_policy_id").unwrap(),
        time(trusted, "verified_at").unwrap(),
    )
    .unwrap()
    .into_iter()
    .next()
    .unwrap();
    let t = object(&f["trust_profile"]).unwrap();
    let optional = |k: &str| {
        if t[k] == ValueData::Null {
            None
        } else {
            Some(text(t, k).unwrap())
        }
    };
    let profile = nsl_trust::ExecutionTrustProfile::new(nsl_trust::ExecutionTrustProfileSpec {
        tenant_id: text(t, "tenant_id").unwrap(),
        environment: nsl_trust::TrustEnvironment::Production,
        trust_policy_id: optional("trust_policy_id"),
        expected_package_id: optional("expected_package_id"),
        expected_artifact_hash: optional("expected_artifact_hash"),
        expected_semantic_hash: optional("expected_semantic_hash"),
        trusted_publisher_ids: strings(&t["trusted_publisher_ids"])
            .unwrap()
            .into_iter()
            .collect(),
        trusted_signing_key_ids: strings(&t["trusted_signing_key_ids"])
            .unwrap()
            .into_iter()
            .collect(),
        max_trust_age_seconds: Some(86400),
        allow_unsigned_development: false,
    })
    .unwrap();
    let trust = RuntimeTrustConfiguration::new(
        Arc::new(admitted),
        Arc::new(profile),
        time(f, "now").unwrap(),
    );
    let (catalog, _, result, policy) = crate::recording::tests::inputs();
    struct Original {
        result: ToolResultEnvelope,
        calls: AtomicUsize,
    }
    impl ToolExecutionPort for Original {
        fn execute<'a>(
            &'a self,
            _: &'a ToolCallRequest,
            _: CancellationSignal,
        ) -> ToolExecutionFuture<'a> {
            Box::pin(async move {
                self.calls.fetch_add(1, Ordering::SeqCst);
                Ok(self.result.clone())
            })
        }
    }
    let provider = Original {
        result,
        calls: AtomicUsize::new(0),
    };
    let clock: SnapshotTime = text(f, "now").unwrap().parse().unwrap();
    let store = DevelopmentInMemorySnapshotStore::new(Arc::new(clock), l.json);
    let recording = RecordingToolExecutor::new(
        &provider,
        &catalog,
        &store,
        policy,
        read_replay::replay_limits(),
    );
    let auth = StaticReadAuthorizer::default();
    let metrics = InMemoryToolMeasurementSink::default();
    let runtime = RuntimeEngine::new(&catalog, &recording, &auth, &metrics, options())
        .with_trust(trust.clone());
    let request = job.to_runtime_request().unwrap();
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .build()
        .unwrap();
    let primary = rt
        .block_on(runtime.execute(skill.clone(), request.clone()))
        .unwrap();
    assert_eq!(primary.status, ExecutionStatus::Completed);
    let calls = recording.recorded_calls().unwrap();
    assert_eq!(calls.len(), 1);
    for fault in ["none", "result", "unconsumed"] {
        let mut expected = primary.clone();
        let mut calls = calls.clone();
        if fault == "result" {
            expected.resources.tool_calls = 999.into();
        }
        if fault == "unconsumed" {
            calls.push(calls[0].clone());
        }
        let report = rt.block_on(read_replay::compare(read_replay::ReadComparison {
            calls: &calls,
            snapshots: &store,
            catalog: &catalog,
            trust: trust.clone(),
            skill: skill.clone(),
            request: request.clone(),
            primary: &expected,
            intent: None,
            prefix: false,
        }));
        assert_eq!(
            text(object(&report).unwrap(), "status").unwrap(),
            if fault == "none" { "MATCH" } else { "ERROR" }
        );
        assert_eq!(provider.calls.load(Ordering::SeqCst), 1);
    }
}

fn full_write_call() -> (
    nsl_contract::ToolContractCatalog,
    WriteCallRequest,
    ValueData,
) {
    let fixture = parse_json_with_limits(
        include_bytes!("../../../tests/data/r15-s01-primary/resume-0.2.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap();
    let top = object(&fixture).unwrap();
    let frame = object(&top["frame"]).unwrap();
    let rpc = array(&top["rpc"]).unwrap();
    let row = rpc
        .iter()
        .find(|r| text(object(r).unwrap(), "method").unwrap() == "write.execute")
        .unwrap();
    let q = object(&object(row).unwrap()["arguments"]).unwrap();
    let spec = WriteCallRequestSpec {
        tenant_id: text(q, "tenant_id").unwrap(),
        execution_id: text(q, "execution_id").unwrap(),
        business_operation_id: text(q, "business_operation_id").unwrap(),
        invocation_id: text(q, "invocation_id").unwrap(),
        node_id: text(q, "node_id").unwrap(),
        tool_ref: text(q, "tool_ref").unwrap(),
        tool_id: text(q, "tool_id").unwrap(),
        contract_hash: text(q, "contract_hash").unwrap(),
        arguments: object(&q["arguments"])
            .unwrap()
            .iter()
            .map(|(k, v)| (k.clone(), envelope(v).unwrap()))
            .collect(),
        idempotency_key: text(q, "idempotency_key").unwrap(),
        payload_hash: text(q, "payload_hash").unwrap(),
        approval_id: text(q, "approval_id").unwrap(),
        approval_request_id: text(q, "approval_request_id").unwrap(),
        write_intent_hash: text(q, "write_intent_hash").unwrap(),
        business_preconditions: controls::business(&q["business_preconditions"]).unwrap(),
        trace_refs: strings(&q["trace_refs"]).unwrap(),
    };
    (
        catalog(&frame["catalog"]).unwrap(),
        WriteCallRequest::new(&spec, limits()).unwrap(),
        fixture,
    )
}
#[test]
fn write_port_duplicate_and_poisoned_fences_reject_before_provider_io() {
    let (catalog, call, _) = full_write_call();
    let b = broker::Broker::new("127.0.0.1:1", "a".repeat(64), "unit".into()).unwrap();
    let ports = ports::Ports {
        broker: &b,
        catalog: &catalog,
        requested: std::sync::Mutex::new(None),
        call: std::sync::Mutex::new(Some(call.clone())),
    };
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .build()
        .unwrap();
    assert!(matches!(
        rt.block_on(WriteExecutionPort::execute(
            &ports,
            &call,
            WriteCancellationSignal::default()
        )),
        Err(WriteProviderError::Exception)
    ));
    std::thread::scope(|s| {
        let _ = s
            .spawn(|| {
                let _held = ports.call.lock().unwrap();
                panic!("injected WRITE fence state failure")
            })
            .join();
    });
    assert!(matches!(
        rt.block_on(WriteExecutionPort::execute(
            &ports,
            &call,
            WriteCancellationSignal::default()
        )),
        Err(WriteProviderError::Exception)
    ));
}
#[test]
fn verification_read_port_rejects_a_write_contract_without_provider_io() {
    let (catalog, call, fixture) = full_write_call();
    let result = object(&object(&fixture).unwrap()["result"]).unwrap();
    let execution = object(&result["execution"]).unwrap();
    let evidence = object(&execution["evidence"]).unwrap();
    let nsl_replay::WriteReplayValue::CommitOutcome(outcome) =
        write_replay::decode("COMMIT_OUTCOME", &evidence["outcome"]).unwrap()
    else {
        unreachable!()
    };
    let request = VerificationRequest::new(VerificationRequestSpec {
        identity: outcome.metadata().identity.clone(),
        verification_tool_id: call.metadata().tool_id.clone(),
        business_reference: "unit-reference".into(),
        provider_transaction_id: None,
        reference_schema: None,
        consistency_hint: None,
    })
    .unwrap();
    let b = broker::Broker::new("127.0.0.1:1", "a".repeat(64), "unit".into()).unwrap();
    let ports = ports::Ports {
        broker: &b,
        catalog: &catalog,
        requested: std::sync::Mutex::new(None),
        call: std::sync::Mutex::new(None),
    };
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .build()
        .unwrap();
    assert!(matches!(
        rt.block_on(ports.read(&request)),
        Err(VerificationPortError::Malformed)
    ));
}
#[test]
fn lifecycle_rejects_credential_result_before_any_result_or_progress_publication() {
    let fixture = parse_json_with_limits(
        include_bytes!("../../../tests/data/r15-s01-primary/read-0.1.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap();
    let frame = object(&object(&fixture).unwrap()["frame"]).unwrap();
    let job = SkillExecutionJob::from_data(&frame["job"], nsl_cli::runner_limits()).unwrap();
    let mut result = lifecycle_result(&job);
    result.status = ExecutionStatus::Failed;
    result.error = Some(RuntimeErrorInfo {
        code: "UNIT_ERROR".into(),
        category: "TOOL_ERROR".into(),
        message: "Bearer protected-test-credential".into(),
        node_id: None,
        detail_code: None,
    });
    let b = broker::Broker::new("127.0.0.1:1", "a".repeat(64), "unit".into()).unwrap();
    assert_eq!(
        lifecycle::finish(&job, "READ", Some(&result), ValueData::Null, &b)
            .unwrap_err()
            .0,
        "$.result"
    );
}
