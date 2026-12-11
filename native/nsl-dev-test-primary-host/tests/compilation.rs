use super::*;
fn input() -> ValueData {
    let fixture = parse_json_with_limits(
        include_bytes!("../../../tests/data/r15-s01-primary/read-0.2.json"),
        nsl_cli::runner_limits().json,
    )
    .unwrap();
    let f = object(&fixture).unwrap();
    obj([
        ("format", "NEX-NSL-DEV-TEST-COMPILE".into()),
        ("schema_version", "1.0".into()),
        ("source_id", "memory:root".into()),
        ("logical_path", "memory/root.ns".into()),
        ("source", f["source"].clone()),
        ("catalog", f["catalog"].clone()),
        ("includes", obj([])),
        (
            "limits",
            obj([
                ("max_nesting", ValueData::Number(16.into())),
                ("max_bytes", ValueData::Number(8_388_608.into())),
                ("max_depth", ValueData::Number(128.into())),
                ("max_nodes", ValueData::Number(100_000.into())),
                ("max_include_depth", ValueData::Number(16.into())),
                ("max_include_files", ValueData::Number(100.into())),
                ("max_source_bytes", ValueData::Number(10_485_760.into())),
            ]),
        ),
    ])
}
fn edit(v: &mut ValueData, key: &str, value: ValueData) {
    let ValueData::Object(o) = v else {
        panic!("object")
    };
    o.insert(key.into(), value);
}
#[test]
fn native_compiler_returns_exact_signed_source_bytes_and_hashes() {
    for bytes in [
        include_bytes!("../../../tests/data/r15-s01-primary/read-0.1.json").as_slice(),
        include_bytes!("../../../tests/data/r15-s01-primary/read-0.2.json").as_slice(),
        include_bytes!("../../../tests/data/r15-s01-primary/suspend-0.2.json").as_slice(),
    ] {
        let fixture = parse_json_with_limits(bytes, nsl_cli::runner_limits().json).unwrap();
        let f = object(&fixture).unwrap();
        let mut v = input();
        edit(&mut v, "source", f["source"].clone());
        edit(&mut v, "catalog", f["catalog"].clone());
        let out = compilation::compile(&v).unwrap();
        let o = object(&out).unwrap();
        assert_eq!(o["compiled"], ValueData::Bool(true));
        assert_eq!(o["nso_hex"], f["nso_hex"]);
        assert_eq!(o["semantic_hash"], f["semantic_hash"]);
    }
}
#[test]
fn bounded_compile_metadata_numbers_and_json_limits_are_typed() {
    for (key, maximum) in [
        ("max_nesting", 16),
        ("max_bytes", 8_388_608),
        ("max_depth", 128),
        ("max_nodes", 100_000),
        ("max_include_depth", 16),
        ("max_include_files", 100),
        ("max_source_bytes", 10_485_760),
    ] {
        for value in [
            ValueData::Null,
            "bad".into(),
            ValueData::Number((-1).into()),
            ValueData::Number((maximum + 1).into()),
        ] {
            let mut v = input();
            let ValueData::Object(o) = &mut v else {
                unreachable!()
            };
            edit(o.get_mut("limits").unwrap(), key, value);
            assert!(compilation::compile(&v).is_err());
        }
    }
    for (key, value) in [
        ("schema_version", "2.0"),
        ("source_id", ""),
        ("logical_path", "bad.txt"),
    ] {
        let mut v = input();
        edit(&mut v, key, value.into());
        assert!(compilation::compile(&v).is_err());
    }
    let mut v = input();
    let ValueData::Object(o) = &mut v else {
        unreachable!()
    };
    edit(
        o.get_mut("limits").unwrap(),
        "max_source_bytes",
        ValueData::Number(0.into()),
    );
    assert!(compilation::compile(&v).is_err());
    for key in ["max_nesting", "max_bytes", "max_depth", "max_nodes"] {
        let mut v = input();
        let ValueData::Object(o) = &mut v else {
            unreachable!()
        };
        edit(
            o.get_mut("limits").unwrap(),
            key,
            ValueData::Number(0.into()),
        );
        let out = compilation::compile(&v).unwrap();
        assert_eq!(object(&out).unwrap()["compiled"], ValueData::Bool(false));
    }
}
#[test]
fn compiler_error_phases_codes_spans_and_untyped_failures_are_preserved() {
    let source = text(object(&input()).unwrap(), "source").unwrap();
    let replacements = [
        source.replace("language NSL \"0.2\";", "language NSL \"9.9\";"),
        source.replace("emit {reference:", "emit @ {reference:"),
        source.replace("emit {reference:", "emit {reference:missing + "),
        source.replace("let command=read", "let command=unknown read"),
    ];
    for source in replacements {
        let mut v = input();
        edit(&mut v, "source", ValueData::String(source));
        let out = compilation::compile(&v).unwrap();
        let o = object(&out).unwrap();
        assert_eq!(o["compiled"], ValueData::Bool(false));
        let d = object(&o["diagnostic"]).unwrap();
        assert_ne!(d["span"], ValueData::Null);
    }
    for literal in [
        "9".repeat(4301),
        format!("{}1{}", "(".repeat(17), ")".repeat(17)),
        "²s".into(),
    ] {
        let mut v = input();
        let at = source.find("emit {reference:").unwrap();
        let literal = format!("{}let overflow={literal};{}", &source[..at], &source[at..]);
        edit(&mut v, "source", ValueData::String(literal));
        let out = compilation::compile(&v).unwrap();
        let d = object(&object(&out).unwrap()["diagnostic"]).unwrap();
        assert_eq!(d["code"], ValueData::Null);
        assert_ne!(d["span"], ValueData::Null);
    }
}
#[test]
fn include_failures_preserve_declared_locations_and_codeless_identity_rejection() {
    let source = text(object(&input()).unwrap(), "source")
        .unwrap()
        .replace("requires {", "include \"part.ns\";requires {");
    for (id, fragment) in [
        ("fragment:one", "include \"part.ns\";"),
        ("memory:root", ""),
    ] {
        let mut v = input();
        edit(&mut v, "source", ValueData::String(source.clone()));
        edit(
            &mut v,
            "includes",
            obj([(
                "memory/part.ns",
                obj([("source_id", id.into()), ("source", fragment.into())]),
            )]),
        );
        let out = compilation::compile(&v).unwrap();
        let d = object(&object(&out).unwrap()["diagnostic"]).unwrap();
        assert_eq!(d["phase"], "INCLUDE".into());
        assert_ne!(d["span"], ValueData::Null);
    }
    let mut v = input();
    edit(&mut v, "source", ValueData::String(source));
    let out = compilation::compile(&v).unwrap();
    assert_eq!(
        object(&object(&out).unwrap()["diagnostic"]).unwrap()["code"],
        "NSL-E2309".into()
    );
}

#[test]
fn compiler_metadata_credentials_and_invalid_include_identities_are_rejected() {
    let mut v = input();
    let ValueData::Object(o) = &mut v else {
        unreachable!()
    };
    o.insert(
        "source_id".into(),
        "Bearer protected-test-credential".into(),
    );
    assert!(compilation::compile(&v).is_err());
    for (path, id) in [("fragment.ns", ""), ("", "fragment")] {
        let mut v = input();
        let ValueData::Object(o) = &mut v else {
            unreachable!()
        };
        o.insert(
            "includes".into(),
            ValueData::Object(
                [(
                    path.into(),
                    obj([("source_id", id.into()), ("source", "".into())]),
                )]
                .into(),
            ),
        );
        assert!(compilation::compile(&v).is_err());
    }
}

#[test]
fn successful_compile_cannot_publish_a_hex_result_over_the_single_frame_limit() {
    use std::{fs, io::Cursor};
    let mut v = input();
    let source = text(object(&v).unwrap(), "source").unwrap().replace(
        "command.currency",
        &format!("\"{}\"", "a".repeat(4_200_000)),
    );
    edit(&mut v, "source", ValueData::String(source));
    let raw = canonical_json(&v).unwrap();
    assert!(raw.len() < 8_388_608);
    let directory =
        std::env::temp_dir().join(format!("r15-primary-output-limit-{}", std::process::id()));
    let _ = fs::remove_dir_all(&directory);
    fs::create_dir(&directory).unwrap();
    let profile = directory.join("profile.json");
    let data = obj([
        ("mode", "DEV_TEST_RUST_PRIMARY".into()),
        ("input_hash", crate::digest(&raw).as_str().into()),
        ("broker_address", "127.0.0.1:1".into()),
        ("session_nonce", ValueData::String("a".repeat(64))),
    ]);
    fs::write(&profile, canonical_json(&data).unwrap()).unwrap();
    let mut output = vec![];
    let result = crate::serve(&mut Cursor::new(raw), &mut output, &profile);
    fs::remove_dir_all(&directory).unwrap();
    assert!(result.is_err());
    assert!(output.is_empty());
}
