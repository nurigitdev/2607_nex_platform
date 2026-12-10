use super::*;
use std::{
    fs,
    io::Cursor,
    sync::atomic::{AtomicUsize, Ordering},
};
static COUNTER: AtomicUsize = AtomicUsize::new(0);
fn fixture() -> ValueData {
    parse_json_with_limits(
        include_bytes!("fixture.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap()
}
fn run(v: &ValueData) -> HResult<ValueData> {
    evaluate(&canonical_json(v).unwrap())
}
#[test]
fn normal_request_is_only_an_observation() {
    let v = fixture();
    let result = run(&v).unwrap();
    let m = object(&result).unwrap();
    assert_eq!(m["phase"], "REQUEST".into());
    assert_eq!(
        m["expected_request"],
        object(&object(&v).unwrap()["observation"]).unwrap()["write_request"]
    );
}
#[test]
fn malformed_is_not_an_execution() {
    for v in [
        b"".as_slice(),
        b"{}",
        b"NaN",
        b"[]",
        b"{\"x\":1,\"x\":2}",
        b" {}",
        &[255],
    ] {
        assert!(evaluate(v).is_err());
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
fn bounded_schema_mutation_never_panics_or_opens_a_live_port() {
    let original = fixture();
    let mut all = vec![];
    paths(&original, &mut vec![], &mut all);
    assert!(all.len() > 200);
    let replacements = [
        ValueData::Null,
        ValueData::Bool(false),
        ValueData::Bool(true),
        ValueData::Number("-1".parse().unwrap()),
        ValueData::String(String::new()),
        "bad".into(),
        ValueData::Object(BTreeMap::new()),
        ValueData::Array(vec![]),
    ];
    for path in all {
        for replacement in &replacements {
            let mut v = original.clone();
            *at(&mut v, &path) = replacement.clone();
            let _ = run(&v);
        }
    }
}
fn changed(path: &[&str], replacement: ValueData) -> ValueData {
    let mut v = fixture();
    let parts = path
        .iter()
        .map(|p| Part::Key((*p).into()))
        .collect::<Vec<_>>();
    *at(&mut v, &parts) = replacement;
    v
}
#[test]
fn approved_evidence_still_needs_binding_issuer_and_ttl() {
    for (path, value, phase) in [
        (
            &["observation", "approval_verified"][..],
            ValueData::Bool(false),
            "APPROVAL",
        ),
        (
            &["observation", "approval", "expires_at"][..],
            "2026-10-22T13:00:00+00:00".into(),
            "APPROVAL",
        ),
        (
            &["observation", "approval", "decision"][..],
            "REJECTED".into(),
            "APPROVAL",
        ),
    ] {
        let result = run(&changed(path, value)).unwrap();
        assert_eq!(object(&result).unwrap()["phase"], phase.into());
    }
    for field in [
        "tenant_id",
        "execution_id",
        "business_operation_id",
        "approval_id",
        "approval_request_id",
        "write_intent_hash",
        "payload_hash",
        "skill_semantic_hash",
    ] {
        let value = if field.contains("hash") {
            format!("sha256:{}", "0".repeat(64))
        } else {
            "other".into()
        };
        let result = run(&changed(
            &["observation", "approval", field],
            ValueData::String(value),
        ))
        .unwrap();
        assert_eq!(object(&result).unwrap()["phase"], "APPROVAL".into());
    }
}
#[test]
fn current_policy_and_native_guard_never_reserve() {
    for (field, value) in [
        ("effect", "DENY"),
        ("subject_id", "other"),
        ("tool_id", "OTHER.WRITE"),
    ] {
        let r = run(&changed(
            &["observation", "policy", "decision", field],
            value.into(),
        ))
        .unwrap();
        assert_eq!(object(&r).unwrap()["phase"], "GUARD".into());
    }
    let r = run(&changed(
        &["observation", "controls", "evaluated_at"],
        "2026-10-22T13:00:30+00:00".into(),
    ))
    .unwrap();
    assert_eq!(object(&r).unwrap()["phase"], "GUARD".into());
    for field in [
        "runtime_preflight_passed",
        "idempotency_ready",
        "durability_ready",
        "trust_valid",
        "replay_live_write_allowed",
        "intent_binding_valid",
    ] {
        let r = run(&changed(
            &["observation", "controls", "execution", field],
            ValueData::Bool(false),
        ))
        .unwrap();
        assert_eq!(object(&r).unwrap()["phase"], "GUARD".into());
    }
}
#[test]
fn idempotency_reuse_and_pending_do_not_create_a_request() {
    let v = changed(
        &["observation", "reservation", "result", "disposition"],
        "REUSED".into(),
    );
    let result = run(&v).unwrap();
    assert_eq!(object(&result).unwrap()["phase"], "PENDING".into());
    let mut v = v;
    *at(
        &mut v,
        &[
            Part::Key("observation".into()),
            Part::Key("reservation".into()),
            Part::Key("result".into()),
            Part::Key("business_result_ref".into()),
        ],
    ) = "original-business-result".into();
    let result = run(&v).unwrap();
    assert_eq!(object(&result).unwrap()["phase"], "REUSED".into());
    assert_eq!(
        object(
            &run(&changed(
                &["observation", "reservation", "result", "disposition"],
                "CONFLICT".into()
            ))
            .unwrap()
        )
        .unwrap()["phase"],
        "CONFLICT".into()
    );
}
#[test]
fn replay_rejects_extra_missing_or_rebound_calls() {
    let v = changed(&["observation", "reads"], ValueData::Array(vec![]));
    assert!(run(&v).is_err());
    let mut v = fixture();
    let original = object(&object(&v).unwrap()["observation"]).unwrap()["reads"].clone();
    let mut rows = array(&original).unwrap().to_vec();
    rows.push(rows[0].clone());
    *at(
        &mut v,
        &[Part::Key("observation".into()), Part::Key("reads".into())],
    ) = ValueData::Array(rows);
    assert!(run(&v).is_err());
}
#[test]
fn serve_bounds_and_hash_binding_without_disclosing_errors() {
    let dir = std::env::temp_dir().join(format!(
        "write-shadow-unit-{}-{}",
        std::process::id(),
        COUNTER.fetch_add(1, Ordering::Relaxed)
    ));
    fs::create_dir(&dir).unwrap();
    let profile = dir.join("profile.json");
    let raw = include_bytes!("fixture.json");
    fs::write(
        &profile,
        canonical_json(&obj([("input_hash", ValueData::String(digest(raw)))])).unwrap(),
    )
    .unwrap();
    let mut out = vec![];
    serve(&mut Cursor::new(raw), &mut out, &profile).unwrap();
    let result = parse_json_with_limits(&out, nsl_cli::runner_limits().json).unwrap();
    assert_eq!(
        object(&result).unwrap()["format"],
        "NEX-NSL-WRITE-SHADOW-OBSERVATION".into()
    );
    for size in [0, 1, 8_388_607, 8_388_608, 8_388_609] {
        assert!(serve(&mut Cursor::new(vec![b' '; size]), &mut vec![], &profile).is_err());
    }
    fs::write(&profile, b"{}").unwrap();
    assert!(serve(&mut Cursor::new(raw), &mut vec![], &profile).is_err());
    assert!(serve(&mut Cursor::new(raw), &mut vec![], &dir).is_err());
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn observation_codec_defaults_and_verification_hints_are_explicit() {
    let v = fixture();
    let catalog_value = &object(&v).unwrap()["catalog"];
    let mut defaults = catalog_value.clone();
    if let ValueData::Object(o) = &mut defaults
        && let ValueData::Array(rows) = o.get_mut("tools").unwrap()
        && let ValueData::Object(read) = &mut rows[0]
    {
        for name in ["risk", "timeout_ms", "empty_is_valid"] {
            read.remove(name);
        }
    }
    assert!(catalog(&defaults).is_ok());
    let write = &array(&object(catalog_value).unwrap()["tools"]).unwrap()[1];
    let semantics_value = &object(write).unwrap()["write_semantics"];
    for hint in [
        obj([("tool_id", "TEST.VERIFY".into())]),
        obj([(
            "reference_schema",
            obj([("kind", "primitive".into()), ("name", "Int".into())]),
        )]),
        obj([("consistency_hint", "STRONG".into())]),
    ] {
        let mut value = semantics_value.clone();
        if let ValueData::Object(o) = &mut value {
            o.insert("verification".into(), hint);
        }
        assert!(semantics(&value).is_ok());
    }
    for hint in [
        ValueData::Null,
        ValueData::Bool(false),
        obj([]),
        obj([("unknown", ValueData::Bool(true))]),
        obj([("tool_id", ValueData::Bool(true))]),
        obj([("reference_schema", "invalid".into())]),
    ] {
        let mut value = semantics_value.clone();
        if let ValueData::Object(o) = &mut value {
            o.insert("verification".into(), hint.clone());
        }
        if hint != ValueData::Null {
            assert!(semantics(&value).is_err());
        }
    }
    assert!(
        exact(
            &obj([("known", ValueData::Null), ("extra", ValueData::Null)]),
            &["known"],
            &[]
        )
        .is_err()
    );
    assert!(decode_hex(&ValueData::String("0".repeat(8_388_610))).is_err());
    assert!(decode_hex(&"gg".into()).is_err());
    assert!(decode_hex(&"0".into()).is_err());
    assert!(decode_hex(&"".into()).unwrap().is_empty());
    for raw in [
        r#"{"$type":"Decimal","value":"1.25"}"#,
        r#"{"$type":"Money","amount":"1.25","currency":"USD"}"#,
        r#"{"$type":"Date","value":"2026-10-22"}"#,
        r#"{"$type":"DateTime","value":"2026-10-22T13:00:00+00:00"}"#,
        r#"{"nested":[null,true,1,"x",{}]}"#,
    ] {
        let v = parse_json_with_limits(raw.as_bytes(), nsl_cli::runner_limits().json).unwrap();
        assert!(value(&v).is_ok());
    }
    assert!(value(&obj([("$type", "Float".into())])).is_err());
}

#[test]
fn nested_field_removal_and_unknown_fields_fail_without_panics() {
    let original = fixture();
    let mut locations = vec![];
    paths(&original, &mut vec![], &mut locations);
    for path in locations {
        let source = {
            let mut copy = original.clone();
            at(&mut copy, &path).clone()
        };
        if let ValueData::Object(fields) = source {
            for key in fields.keys() {
                let mut v = original.clone();
                if let ValueData::Object(o) = at(&mut v, &path) {
                    o.remove(key);
                }
                let _ = run(&v);
            }
        }
    }
}
struct BrokenReader;
impl Read for BrokenReader {
    fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
        Err(std::io::Error::other("private I/O failure"))
    }
}
struct BrokenWriter;
impl Write for BrokenWriter {
    fn write(&mut self, _: &[u8]) -> std::io::Result<usize> {
        Err(std::io::Error::other("private I/O failure"))
    }
    fn flush(&mut self) -> std::io::Result<()> {
        Ok(())
    }
}
#[test]
fn profile_and_io_faults_are_not_commit_states() {
    let dir = std::env::temp_dir().join(format!(
        "write-shadow-fault-{}-{}",
        std::process::id(),
        COUNTER.fetch_add(1, Ordering::Relaxed)
    ));
    fs::create_dir(&dir).unwrap();
    let profile = dir.join("profile.json");
    let raw = include_bytes!("fixture.json");
    let valid = canonical_json(&obj([("input_hash", ValueData::String(digest(raw)))])).unwrap();
    fs::write(&profile, &valid).unwrap();
    assert!(serve(&mut BrokenReader, &mut vec![], &profile).is_err());
    assert!(serve(&mut Cursor::new(raw), &mut BrokenWriter, &profile).is_err());
    let invalid = b"{}";
    fs::write(
        &profile,
        canonical_json(&obj([("input_hash", ValueData::String(digest(invalid)))])).unwrap(),
    )
    .unwrap();
    let mut output = vec![];
    serve(&mut Cursor::new(invalid), &mut output, &profile).unwrap();
    let data = parse_json_with_limits(&output, nsl_cli::runner_limits().json).unwrap();
    assert_eq!(
        object(&object(&data).unwrap()["observation"]).unwrap()["status"],
        "ERROR".into()
    );
    for contents in [b"[".to_vec(), vec![b' '; 4097]] {
        fs::write(&profile, contents).unwrap();
        assert!(serve(&mut Cursor::new(raw), &mut vec![], &profile).is_err());
    }
    assert!(serve(&mut Cursor::new(raw), &mut vec![], &dir.join("missing")).is_err());
    #[cfg(unix)]
    {
        use std::os::unix::{fs::PermissionsExt, fs::symlink};
        fs::write(&profile, &valid).unwrap();
        let link = dir.join("link");
        symlink(&profile, &link).unwrap();
        assert!(serve(&mut Cursor::new(raw), &mut vec![], &link).is_err());
        fs::set_permissions(&profile, fs::Permissions::from_mode(0o000)).unwrap();
        assert!(serve(&mut Cursor::new(raw), &mut vec![], &profile).is_err());
        fs::set_permissions(&profile, fs::Permissions::from_mode(0o600)).unwrap();
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn first_replay_protocol_failure_blocks_further_consumption() {
    let v = fixture();
    let o = object(&v).unwrap();
    let catalog = catalog(&o["catalog"]).unwrap();
    let job = SkillExecutionJob::from_data(&o["job"], nsl_cli::runner_limits()).unwrap();
    let rows = array(&object(&o["observation"]).unwrap()["reads"]).unwrap();
    let expected = object(&object(&rows[0]).unwrap()["request"]).unwrap();
    let request = ToolCallRequest {
        execution_id: text(expected, "execution_id").unwrap(),
        invocation_id: text(expected, "invocation_id").unwrap(),
        node_id: text(expected, "node_id").unwrap(),
        tool_id: text(expected, "tool_id").unwrap(),
        tool_version: text(expected, "tool_version").unwrap(),
        contract_hash: text(expected, "contract_hash").unwrap(),
        arguments: object(&expected["arguments"])
            .unwrap()
            .iter()
            .map(|(k, v)| (k.clone(), envelope(v).unwrap()))
            .collect(),
        principal: job.spec().principal.principal().clone(),
        authorization_decision_ref: text(expected, "authorization_decision_ref").unwrap(),
    };
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .build()
        .unwrap();
    let replay = replay::ReadReplay {
        rows: &[],
        catalog: &catalog,
        state: Mutex::new((0, false)),
    };
    assert!(
        runtime
            .block_on(replay.execute(&request, CancellationSignal::default()))
            .is_err()
    );
    assert!(
        runtime
            .block_on(replay.execute(&request, CancellationSignal::default()))
            .is_err()
    );
    assert!(replay.consumed().is_err());
    let poisoned = replay::ReadReplay {
        rows,
        catalog: &catalog,
        state: Mutex::new((0, false)),
    };
    std::thread::scope(|scope| {
        let _ = scope
            .spawn(|| {
                let _held = poisoned.state.lock().unwrap();
                panic!("test poison")
            })
            .join();
    });
    assert!(poisoned.consumed().is_err());
    assert!(
        runtime
            .block_on(poisoned.execute(&request, CancellationSignal::default()))
            .is_err()
    );
}

#[test]
fn replay_valid_enum_mismatches_and_recorded_errors_are_checked() {
    let original = fixture();
    let top = object(&original).unwrap();
    let catalog = catalog(&top["catalog"]).unwrap();
    let job = SkillExecutionJob::from_data(&top["job"], nsl_cli::runner_limits()).unwrap();
    let base = array(&object(&top["observation"]).unwrap()["reads"]).unwrap()[0].clone();
    let r = object(&object(&base).unwrap()["request"]).unwrap();
    let request = ToolCallRequest {
        execution_id: text(r, "execution_id").unwrap(),
        invocation_id: text(r, "invocation_id").unwrap(),
        node_id: text(r, "node_id").unwrap(),
        tool_id: text(r, "tool_id").unwrap(),
        tool_version: text(r, "tool_version").unwrap(),
        contract_hash: text(r, "contract_hash").unwrap(),
        arguments: object(&r["arguments"])
            .unwrap()
            .iter()
            .map(|(k, v)| (k.clone(), envelope(v).unwrap()))
            .collect(),
        principal: job.spec().principal.principal().clone(),
        authorization_decision_ref: text(r, "authorization_decision_ref").unwrap(),
    };
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .build()
        .unwrap();
    for (field, value) in [
        ("classification", "PUBLIC"),
        ("presence", "ABSENT"),
        ("completeness", "UNKNOWN"),
        ("snapshot_ref", "snapshot:recorded"),
    ] {
        let mut row = base.clone();
        if let ValueData::Object(o) = &mut row
            && let ValueData::Object(result) = o.get_mut("result").unwrap()
        {
            result.insert(field.into(), value.into());
        }
        let rows = [row];
        let replay = replay::ReadReplay {
            rows: &rows,
            catalog: &catalog,
            state: Mutex::new((0, false)),
        };
        let result = runtime.block_on(replay.execute(&request, CancellationSignal::default()));
        if matches!(field, "classification" | "presence") {
            assert!(result.is_err())
        } else {
            assert!(result.is_ok())
        }
    }
    for (code, value) in [
        ("", ValueData::Null),
        ("ERR", ValueData::Bool(false)),
        ("ERR", ValueData::Null),
    ] {
        let mut row = base.clone();
        if let ValueData::Object(o) = &mut row {
            o.insert("result".into(), value.clone());
            o.insert(
                "error".into(),
                obj([
                    ("code", code.into()),
                    ("message", "Recorded unavailable READ".into()),
                ]),
            );
        }
        let rows = [row];
        let replay = replay::ReadReplay {
            rows: &rows,
            catalog: &catalog,
            state: Mutex::new((0, false)),
        };
        assert!(
            runtime
                .block_on(replay.execute(&request, CancellationSignal::default()))
                .is_err()
        );
        if code == "ERR" && value == ValueData::Null {
            assert!(replay.consumed().is_ok())
        } else {
            assert!(replay.consumed().is_err())
        }
    }
    // Correlated malformed request: matching a recording is not contract validity.
    let mut request = request;
    request.tool_id = "TEST.WRITE".into();
    request.contract_hash = catalog
        .resolve("TEST.WRITE", "1.0.0")
        .unwrap()
        .contract_hash()
        .unwrap()
        .to_string();
    let mut row = base;
    if let ValueData::Object(o) = &mut row
        && let ValueData::Object(r) = o.get_mut("request").unwrap()
    {
        r.insert("tool_id".into(), "TEST.WRITE".into());
        r.insert(
            "contract_hash".into(),
            request.contract_hash.as_str().into(),
        );
    }
    let rows = [row];
    let replay = replay::ReadReplay {
        rows: &rows,
        catalog: &catalog,
        state: Mutex::new((0, false)),
    };
    assert!(
        runtime
            .block_on(replay.execute(&request, CancellationSignal::default()))
            .is_err()
    );
}

#[test]
fn well_formed_foreign_identities_cannot_borrow_a_signed_package() {
    for (path, value) in [
        (
            &["job", "expected_semantic_hash"][..],
            ValueData::String(format!("sha256:{}", "0".repeat(64))),
        ),
        (&["job", "skill_id"][..], "TEST.OTHER".into()),
    ] {
        assert!(run(&changed(path, value)).is_err());
    }
}
