use super::*;
use std::net::TcpListener;
fn run<T>(future: impl std::future::Future<Output = T>) -> T {
    tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .build()
        .unwrap()
        .block_on(future)
}

#[test]
fn cancellation_during_read_preserves_partial_response_and_notifies_cleanup() {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = listener.local_addr().unwrap();
    let worker = std::thread::spawn(move || {
        let (mut stream, _) = listener.accept().unwrap();
        let mut notice = [0; 1];
        stream.read_exact(&mut notice).unwrap();
        assert_eq!(notice, [1]);
        stream.write_all(b"a").unwrap();
        std::thread::sleep(Duration::from_millis(35));
        stream.write_all(b"bc").unwrap();
    });
    let mut stream = TcpStream::connect(address).unwrap();
    stream
        .set_read_timeout(Some(Duration::from_millis(2)))
        .unwrap();
    let cancel = CancellationSignal::default();
    cancel.request();
    let mut notified = false;
    let mut out = [0; 3];
    run(transfer(
        &mut stream,
        &mut out,
        false,
        &cancel,
        &mut notified,
    ))
    .unwrap();
    assert_eq!(&out, b"abc");
    assert!(notified);
    worker.join().unwrap();
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let mut stream = TcpStream::connect(listener.local_addr().unwrap()).unwrap();
    let _peer = listener.accept().unwrap();
    stream.shutdown(std::net::Shutdown::Write).unwrap();
    assert!(
        run(transfer(
            &mut stream,
            &mut [1],
            true,
            &CancellationSignal::default(),
            &mut false
        ))
        .is_err()
    );
}
#[test]
fn recursive_values_preserve_types_and_reject_internal_or_unknown_tags() {
    for raw in [
        "null",
        "true",
        "23",
        "\"한글\"",
        "[1,true,null]",
        "{\"nested\":[1]}",
        r#"{"$type":"Decimal","value":"1.20"}"#,
        r#"{"$type":"Date","value":"2026-12-10"}"#,
        r#"{"$type":"Money","amount":"1.20","currency":"KRW"}"#,
        r#"{"$type":"DateTime","value":"2026-12-10T00:00:00Z"}"#,
    ] {
        let data = document(raw.as_bytes()).unwrap();
        assert!(value(&data).is_ok(), "{raw}");
    }
    for raw in [
        r#"{"$type":"Other","value":"x"}"#,
        r#"{"$type":"Decimal","value":"NaN"}"#,
        r#"{"$type":"Money","amount":"1","currency":"krw"}"#,
    ] {
        assert!(value(&document(raw.as_bytes()).unwrap()).is_err());
    }
}
#[test]
fn bounded_broker_frames_reject_size_eof_bad_json_and_connection_failure() {
    for (raw, valid) in [
        (vec![0, 0, 0, 0], false),
        (8_388_609u32.to_be_bytes().to_vec(), false),
        (vec![], false),
        (vec![0, 0, 0, 2, b'{', b'}'], true),
        (vec![0, 0, 0, 1, 255], false),
        (vec![0, 0, 0, 3, b'{'], false),
    ] {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let address = listener.local_addr().unwrap();
        let thread = std::thread::spawn(move || {
            let (mut stream, _) = listener.accept().unwrap();
            let mut n = [0; 4];
            stream.read_exact(&mut n).unwrap();
            let mut request = vec![0; u32::from_be_bytes(n) as usize];
            stream.read_exact(&mut request).unwrap();
            stream.write_all(&raw).unwrap();
        });
        let result = run(call(address, b"{}", &CancellationSignal::default()));
        if valid {
            assert_eq!(result.unwrap(), ValueData::Object(BTreeMap::new()));
        } else {
            assert!(result.is_err());
        }
        thread.join().unwrap();
    }
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = listener.local_addr().unwrap();
    drop(listener);
    assert!(run(call(address, b"{}", &CancellationSignal::default())).is_err());
    assert!(
        run(call(
            address,
            &vec![0; 8_388_609],
            &CancellationSignal::default()
        ))
        .is_err()
    );
}

fn request() -> (ToolContractCatalog, ToolCallRequest) {
    let data = document(include_bytes!("broker-fixture.json")).unwrap();
    let o = crate::catalog::object(&data).unwrap();
    let catalog = crate::catalog::catalog(&o["catalog"]).unwrap();
    let c = catalog.resolve("TEST.READ", "1.0.0").unwrap();
    let job = crate::catalog::object(&o["job"]).unwrap();
    let principal = VerifiedPrincipalContext::from_data(&job["principal"])
        .unwrap()
        .principal()
        .clone();
    let request = ToolCallRequest {
        execution_id: "exec-a".into(),
        invocation_id: "inv0001".into(),
        node_id: "read0001".into(),
        tool_id: c.tool_id().into(),
        tool_version: c.version().into(),
        contract_hash: c.contract_hash().unwrap().to_string(),
        arguments: BTreeMap::from([(
            "x".into(),
            ValueEnvelope::complete(
                Value::Int("1".parse().unwrap()),
                c.input_types()[0].1.clone(),
                DataClassification::Internal,
            ),
        )]),
        principal,
        authorization_decision_ref: "auth:read".into(),
    };
    (catalog, request)
}
#[test]
fn response_bindings_shapes_types_and_provider_codes_are_checked_before_results() {
    let (catalog, request) = request();
    let base = object([
        ("format", "NEX-NSL-PLATFORM-READ-RESULT".into()),
        ("schema_version", "1.0".into()),
        ("execution_id", "exec-a".into()),
        ("invocation_id", "inv0001".into()),
        ("tool_id", "TEST.READ".into()),
        ("tool_version", "1.0.0".into()),
        ("contract_hash", request.contract_hash.as_str().into()),
        ("value", ValueData::Number("7".parse().unwrap())),
        ("completeness", "COMPLETE".into()),
        ("error", ValueData::Null),
    ]);
    assert!(response(&base, &request).is_ok());
    for key in [
        "format",
        "schema_version",
        "execution_id",
        "invocation_id",
        "tool_id",
        "tool_version",
        "contract_hash",
    ] {
        let mut d = base.clone();
        if let ValueData::Object(o) = &mut d {
            o.insert(key.into(), "other".into());
        }
        assert!(response(&d, &request).is_err());
    }
    assert!(response(&ValueData::Null, &request).is_err());
    for (field, value, valid) in [
        ("value", ValueData::Bool(true), false),
        ("completeness", "OTHER".into(), false),
        ("completeness", "PARTIAL".into(), true),
        ("error", object([("code", "DENIED".into())]), false),
        ("error", object([("code", "".into())]), false),
        ("error", object([("code", "bad code".into())]), false),
        (
            "error",
            object([("code", ValueData::String("x".repeat(129)))]),
            false,
        ),
        ("error", ValueData::Bool(true), false),
        ("error", object([("code", ValueData::Bool(true))]), false),
        (
            "error",
            object([(
                "code",
                "eyJSYNTHETIC_ONLY.TEST_PAYLOAD.NOT_A_REAL_SIGNATURE".into(),
            )]),
            false,
        ),
        ("tool_id", "OTHER".into(), false),
        ("completeness", ValueData::Bool(true), false),
    ] {
        let credential = field == "error" && ensure_no_credential_material(&value).is_err();
        let mut d = base.clone();
        if let ValueData::Object(o) = &mut d {
            o.insert(field.into(), value);
        }
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let address = listener.local_addr().unwrap();
        let thread = std::thread::spawn(move || {
            let (mut s, _) = listener.accept().unwrap();
            let mut n = [0; 4];
            s.read_exact(&mut n).unwrap();
            let mut b = vec![0; u32::from_be_bytes(n) as usize];
            s.read_exact(&mut b).unwrap();
            let bytes = canonical_json(&d).unwrap();
            s.write_all(&(bytes.len() as u32).to_be_bytes()).unwrap();
            s.write_all(&bytes).unwrap();
        });
        let broker = ReadBroker {
            catalog: &catalog,
            address,
            nonce: "fixture",
            job_hash: "fixture",
            context_hash: "fixture",
        };
        let result = run(broker.execute(&request, CancellationSignal::default()));
        assert_eq!(result.is_ok(), valid, "{field}");
        if credential {
            assert!(matches!(result, Err(ToolCallError::Provider(_))));
        }
        thread.join().unwrap();
    }
}
#[test]
fn cancellation_before_write_never_delivers_a_request_frame() {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = listener.local_addr().unwrap();
    let thread = std::thread::spawn(move || {
        let (mut stream, _) = listener.accept().unwrap();
        let mut b = [0];
        assert_eq!(stream.read(&mut b).unwrap(), 0);
    });
    let cancel = CancellationSignal::default();
    cancel.request();
    assert!(matches!(
        run(call(address, b"{}", &cancel)),
        Err(ToolCallError::Cancelled)
    ));
    thread.join().unwrap();
}

#[test]
fn invalid_request_contract_and_principal_do_not_connect() {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    listener.set_nonblocking(true).unwrap();
    let address = listener.local_addr().unwrap();
    for mode in ["missing", "contract", "principal"] {
        let (catalog, mut request) = request();
        match mode {
            "missing" => request.tool_id = "OTHER".into(),
            "contract" => request.contract_hash = "other".into(),
            _ => request.principal.auth_context_ref.clear(),
        }
        let broker = ReadBroker {
            catalog: &catalog,
            address,
            nonce: "fixture",
            job_hash: "fixture",
            context_hash: "fixture",
        };
        assert!(run(broker.execute(&request, CancellationSignal::default())).is_err());
        assert_eq!(
            listener.accept().unwrap_err().kind(),
            std::io::ErrorKind::WouldBlock
        );
    }
}

#[test]
fn unregistered_capability_credentials_and_encoding_budget_are_rejected_before_connect() {
    use nsl_contract::{ToolContract, ToolContractOptions, ToolContractSpec};
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    listener.set_nonblocking(true).unwrap();
    for mode in ["capability", "credential", "decimal-budget"] {
        let (_, mut req) = request();
        let (name, v) = match mode {
            "credential" => (
                "String",
                Value::String("Bearer SYNTHETIC_PRIVATE_MATERIAL".into()),
            ),
            "decimal-budget" => ("Decimal", Value::Decimal("1e999999999".parse().unwrap())),
            _ => ("Int", Value::Int("1".parse().unwrap())),
        };
        let ty = TypeRef::from_data(
            &document(format!(r#"{{"kind":"primitive","name":"{name}"}}"#).as_bytes()).unwrap(),
        )
        .unwrap();
        let contract = ToolContract::new(ToolContractSpec {
            tool_id: req.tool_id.clone(),
            version: req.tool_version.clone(),
            capability: if mode == "capability" {
                "OTHER"
            } else {
                "READ"
            }
            .into(),
            input_types: vec![("x".into(), ty.clone())],
            output_type: ty.clone(),
            required_scope: "read".into(),
            output_classification: DataClassification::Internal,
            options: ToolContractOptions::default(),
        })
        .unwrap();
        req.contract_hash = contract.contract_hash().unwrap().to_string();
        req.arguments = BTreeMap::from([(
            "x".into(),
            ValueEnvelope::complete(v, ty, DataClassification::Internal),
        )]);
        let catalog = ToolContractCatalog::new([contract]).unwrap();
        let broker = ReadBroker {
            catalog: &catalog,
            address: listener.local_addr().unwrap(),
            nonce: "fixture",
            job_hash: "fixture",
            context_hash: "fixture",
        };
        assert!(
            run(broker.execute(&req, CancellationSignal::default())).is_err(),
            "{mode}"
        );
        assert_eq!(
            listener.accept().unwrap_err().kind(),
            std::io::ErrorKind::WouldBlock
        );
    }
}
