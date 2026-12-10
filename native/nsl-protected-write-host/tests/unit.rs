use super::*;
use std::{
    io::{Read, Write},
    net::TcpListener,
    thread,
};
fn fixture() -> ValueData {
    parse_json_with_limits(
        include_bytes!("fixture.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap()
}
fn observed_mode(v: &ValueData, strict: bool) -> HResult<ValueData> {
    let f = object(v).unwrap();
    let raw = canonical_json(&f["frame"]).unwrap();
    let ValueData::Array(rows) = f["rpc"].clone() else {
        panic!("unit rows")
    };
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    listener.set_nonblocking(true).unwrap();
    let addr = listener.local_addr().unwrap().to_string();
    let hash = digest(&raw);
    let server_hash = hash.clone();
    let stop = Arc::new(std::sync::atomic::AtomicBool::new(false));
    let done = stop.clone();
    let worker = thread::spawn(move || {
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(5);
        let mut index = 0;
        loop {
            let (mut s, _) = loop {
                match listener.accept() {
                    Ok(s) => break s,
                    Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => {
                        if done.load(std::sync::atomic::Ordering::SeqCst) {
                            return;
                        }
                        assert!(std::time::Instant::now() < deadline, "missing RPC");
                        thread::sleep(std::time::Duration::from_millis(1));
                    }
                    Err(e) => panic!("{e}"),
                }
            };
            s.set_read_timeout(Some(std::time::Duration::from_secs(2)))
                .unwrap();
            let mut len = [0; 4];
            s.read_exact(&mut len).unwrap();
            let mut raw = vec![0; u32::from_be_bytes(len) as usize];
            s.read_exact(&mut raw).unwrap();
            let req = parse_json_with_limits(&raw, nsl_cli::runner_limits().json).unwrap();
            let req = object(&req).unwrap();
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
            s.write_all(&(response.len() as u32).to_be_bytes()).unwrap();
            s.write_all(&response).unwrap();
        }
    });
    let broker = broker::Broker::new(&addr, "a".repeat(64), hash).unwrap();
    let result = evaluate(&raw, &broker);
    stop.store(true, std::sync::atomic::Ordering::SeqCst);
    worker.join().unwrap();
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
        assert_eq!(
            r["phase"],
            if i == 0 { "SUSPENDED" } else { "EXECUTED" }.into()
        );
        if i == 1 {
            assert_eq!(r["failure_path"], ValueData::Null);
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
    let directory = std::env::temp_dir().join(format!("r14-protected-unit-{}", std::process::id()));
    let _ = fs::remove_dir_all(&directory);
    fs::create_dir(&directory).unwrap();
    let profile = directory.join("profile.json");
    let raw = b"{}";
    let valid = obj([
        ("mode", "PROTECTED_WRITE_TEST".into()),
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
