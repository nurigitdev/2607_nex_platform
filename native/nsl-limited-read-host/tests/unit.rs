use super::*;
use std::sync::atomic::{AtomicUsize, Ordering};
static SEQUENCE: AtomicUsize = AtomicUsize::new(0);
struct Fixture(PathBuf, ValueData, ValueData);
impl Fixture {
    fn new() -> Self {
        let root = std::env::temp_dir().join(format!(
            "nex-read-host-{}-{}",
            std::process::id(),
            SEQUENCE.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&root).unwrap();
        // Match ReadHost::load: canonical roots include the Windows verbatim prefix.
        let root = root.canonicalize().unwrap();
        let data = document(include_bytes!("fixture.json")).unwrap();
        let o = object(&data).unwrap();
        let hex = string(&o["package_hex"]).unwrap();
        let pkg: Vec<u8> = hex
            .as_bytes()
            .as_chunks::<2>()
            .0
            .iter()
            .map(|b| u8::from_str_radix(std::str::from_utf8(b).unwrap(), 16).unwrap())
            .collect();
        fs::write(root.join("skill.nsp"), pkg).unwrap();
        fs::write(
            root.join("catalog.json"),
            canonical_json(&o["catalog"]).unwrap(),
        )
        .unwrap();
        let raw = format!(
            r#"{{"format":"NEX-NSL-LIMITED-READ-HOST","schema_version":"1.0","package":"skill.nsp","catalog":"catalog.json","verification_keys":{{}},"broker_address":"127.0.0.1:1","session_nonce":"{}","job_hash":"sha256:0000000000000000000000000000000000000000000000000000000000000000","context_projection_hash":"sha256:0000000000000000000000000000000000000000000000000000000000000000","realm":"REHEARSAL","owner_hash":"sha256:0000000000000000000000000000000000000000000000000000000000000000","tenant_id":"test-tenant","subject_id":"test-subject","admission_sha256":"0000000000000000000000000000000000000000000000000000000000000000"}}"#,
            "0".repeat(64)
        );
        let mut profile = document(raw.as_bytes()).unwrap();
        if let ValueData::Object(p) = &mut profile {
            p.insert("verification_keys".into(), o["verification_keys"].clone());
        }
        Self(root, profile, o["job"].clone())
    }
    fn write(&self) -> PathBuf {
        let p = self.0.join("host.json");
        fs::write(&p, canonical_json(&self.1).unwrap()).unwrap();
        p
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
#[test]
fn exact_reference_and_job_binding() {
    let mut f = Fixture::new();
    let mut host = ReadHost::load(&f.write()).unwrap();
    let job = SkillExecutionJob::from_data(&f.2, runner_limits()).unwrap();
    assert_eq!(host.execute(&job).unwrap_err().0, RunnerErrorKind::Identity);
    host.job_hash = digest(&job.to_bytes());
    assert!(host.skills.len() == 1);
    let s = host.skills.values_mut().next().unwrap();
    Arc::make_mut(s).semantic_hash = PayloadHash::from_digest([0; 32]);
    assert_eq!(host.execute(&job).unwrap_err().0, RunnerErrorKind::Identity);
    host.skills.clear();
    assert_eq!(
        host.execute(&job).unwrap_err().0,
        RunnerErrorKind::Resolution
    );
    if let ValueData::Object(p) = &mut f.1 {
        p.insert("format".into(), "other".into());
    }
    assert!(ReadHost::load(&f.write()).is_err());
}
#[test]
fn profile_types_versions_network_and_key_boundaries() {
    for (field, value) in [
        ("schema_version", "2.0"),
        ("package", "../escape"),
        ("package", "/absolute"),
        ("package", "a\\b"),
        ("catalog", "C:drive"),
        ("broker_address", "0.0.0.0:1234"),
        ("broker_address", "[::1]:1234"),
        ("broker_address", "127.0.0.1:0"),
        ("broker_address", "bad"),
        ("session_nonce", "short"),
    ] {
        let mut f = Fixture::new();
        if let ValueData::Object(p) = &mut f.1 {
            p.insert(field.into(), value.into());
        }
        assert!(ReadHost::load(&f.write()).is_err(), "{field}");
    }
    for n in [0, 1, 63, 65] {
        assert!(unhex(&"0".repeat(n)).is_err());
    }
    assert_eq!(unhex(&"Af".repeat(32)).unwrap(), vec![175; 32]);
    assert!(unhex(&"z".repeat(64)).is_err());
    for raw in [b"".as_slice(), b"{", b"{\"a\":1,\"a\":2}", b"NaN", &[255]] {
        assert!(document(raw).is_err());
    }
    assert!(document(&vec![b' '; 8_388_609]).is_err());
}
#[test]
fn file_and_asset_bounds_no_links_or_escape() {
    let f = Fixture::new();
    let p = f.0.join("data");
    for n in [0, 1, 7, 8, 9] {
        fs::write(&p, vec![b'x'; n]).unwrap();
        assert_eq!(bounded_file(&p, 8).is_ok(), n > 0 && n <= 8);
    }
    assert!(bounded_file(&f.0, 8).is_err());
    for path in [
        "", ".", "..", "a//b", "a/../b", "/root", "C:x", "a\\b", "missing",
    ] {
        assert!(asset(&f.0, path).is_err());
    }
    fs::create_dir(f.0.join("nested")).unwrap();
    fs::write(f.0.join("nested/value"), b"x").unwrap();
    assert_eq!(asset(&f.0, "nested/value").unwrap(), b"x");
}
#[test]
fn read_catalog_rejects_unknown_capability_internal_optional_and_malformed_fields() {
    let f = Fixture::new();
    let mut data = document(&fs::read(f.0.join("catalog.json")).unwrap()).unwrap();
    assert!(catalog(&data).is_ok());
    if let ValueData::Object(o) = &mut data
        && let ValueData::Array(rows) = o.get_mut("tools").unwrap()
        && let ValueData::Object(row) = &mut rows[0]
    {
        row.insert("capability".into(), "WRITE".into());
    }
    assert!(catalog(&data).is_err());
    for raw in [
        r#"{"tools":null}"#,
        r#"{"tools":[{}]}"#,
        r#"{"tools":[],"extra":1}"#,
        r#"{"tools":"bad"}"#,
    ] {
        assert!(catalog(&document(raw.as_bytes()).unwrap()).is_err());
    }
    assert!(string(&ValueData::Null).is_err());
    assert!(array(&ValueData::Null).is_err());
    assert!(boolean(&ValueData::Null).is_err());
}

#[test]
fn catalog_optional_defaults_and_invalid_contract_fields() {
    let f = Fixture::new();
    let original = document(&fs::read(f.0.join("catalog.json")).unwrap()).unwrap();
    for (field, value, valid) in [
        ("timeout_ms", ValueData::Null, false),
        ("timeout_ms", "30000".into(), false),
        ("timeout_ms", ValueData::Number("0".parse().unwrap()), false),
        ("risk", "READ_ONLY".into(), true),
        ("empty_is_valid", ValueData::Bool(false), true),
        ("output_classification", "OTHER".into(), false),
        ("output", ValueData::Null, false),
        ("inputs", ValueData::Null, false),
        ("required_scope", ValueData::Null, false),
    ] {
        let mut data = original.clone();
        if let ValueData::Object(o) = &mut data
            && let ValueData::Array(rows) = o.get_mut("tools").unwrap()
            && let ValueData::Object(row) = &mut rows[0]
        {
            row.insert(field.into(), value);
        }
        assert_eq!(catalog(&data).is_ok(), valid, "{field}");
    }
    let mut data = original.clone();
    if let ValueData::Object(o) = &mut data
        && let ValueData::Array(rows) = o.get_mut("tools").unwrap()
        && let ValueData::Object(row) = &mut rows[0]
    {
        for key in ["timeout_ms", "risk", "empty_is_valid"] {
            row.remove(key);
        }
    }
    assert!(catalog(&data).is_ok());
}
#[test]
#[cfg(unix)]
fn symlinked_profiles_and_assets_are_refused() {
    use std::os::unix::fs::symlink;
    let f = Fixture::new();
    let profile = f.write();
    let link = f.0.join("link.json");
    symlink(&profile, &link).unwrap();
    assert!(ReadHost::load(&link).is_err());
    let data = f.0.join("data");
    fs::write(&data, b"x").unwrap();
    symlink(&data, f.0.join("linked-data")).unwrap();
    assert!(asset(&f.0, "linked-data").is_err());
}

#[test]
fn malformed_catalog_signature_keys_and_missing_files_are_refused() {
    assert!(ReadHost::load(Path::new("")).is_err());
    assert!(ReadHost::load(Path::new("missing/host.json")).is_err());
    let f = Fixture::new();
    assert!(bounded_file(&f.0.join("missing"), 8).is_err());
    for field in [
        "format",
        "package",
        "verification_keys",
        "job_hash",
        "context_projection_hash",
    ] {
        let mut f = Fixture::new();
        if let ValueData::Object(o) = &mut f.1 {
            o.insert(field.into(), ValueData::Null);
        }
        assert!(ReadHost::load(&f.write()).is_err(), "{field}");
    }
    for mode in [
        "key-id",
        "signature",
        "credential",
        "invalid-output",
        "invalid-input",
        "duplicate",
    ] {
        let mut f = Fixture::new();
        if mode == "key-id" {
            if let ValueData::Object(o) = &mut f.1 {
                o.insert(
                    "verification_keys".into(),
                    ValueData::Object(BTreeMap::from([(
                        "".into(),
                        "00".repeat(32).as_str().into(),
                    )])),
                );
            }
        } else if mode == "signature" {
            fs::write(f.0.join("skill.nsp"), b"broken archive").unwrap();
        } else {
            let mut data = document(&fs::read(f.0.join("catalog.json")).unwrap()).unwrap();
            if let ValueData::Object(o) = &mut data
                && let ValueData::Array(rows) = o.get_mut("tools").unwrap()
            {
                if mode == "duplicate" {
                    rows.push(rows[0].clone());
                } else if let ValueData::Object(row) = &mut rows[0] {
                    match mode {
                        "credential" => {
                            row.insert(
                                "required_scope".into(),
                                "Bearer SYNTHETIC_PRIVATE_MATERIAL".into(),
                            );
                        }
                        "invalid-output" => {
                            row.insert("output".into(), ValueData::Object(BTreeMap::new()));
                        }
                        _ => {
                            row.insert(
                                "inputs".into(),
                                ValueData::Array(vec![ValueData::Object(BTreeMap::from([
                                    ("name".into(), "x".into()),
                                    ("type".into(), ValueData::Null),
                                ]))]),
                            );
                        }
                    }
                }
            }
            fs::write(f.0.join("catalog.json"), canonical_json(&data).unwrap()).unwrap();
        }
        assert!(ReadHost::load(&f.write()).is_err(), "{mode}");
    }
}

#[test]
fn runtime_input_type_failure_is_not_a_provider_call() {
    let mut f = Fixture::new();
    if let ValueData::Object(o) = &mut f.2
        && let ValueData::Object(inputs) = o.get_mut("inputs").unwrap()
    {
        for value in inputs.values_mut() {
            *value = "invalid-input-type".into();
        }
    }
    let job = SkillExecutionJob::from_data(&f.2, runner_limits()).unwrap();
    let mut host = ReadHost::load(&f.write()).unwrap();
    host.job_hash = digest(&job.to_bytes());
    assert_eq!(host.execute(&job).unwrap_err().0, RunnerErrorKind::Runtime);
}

#[test]
#[cfg(unix)]
fn file_permission_failure_and_noncanonical_root_fail_closed() {
    use std::os::unix::fs::PermissionsExt;
    let f = Fixture::new();
    let path = f.0.join("denied");
    fs::write(&path, b"x").unwrap();
    fs::set_permissions(&path, fs::Permissions::from_mode(0o0)).unwrap();
    assert!(bounded_file(&path, 8).is_err());
    fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
    fs::create_dir(f.0.join("nested")).unwrap();
    assert!(asset(&f.0.join("nested/.."), "denied").is_err());
}

#[test]
fn rehearsal_scope_owner_pins_and_tenant_are_required_before_runtime() {
    for (key, value) in [
        ("realm", "PRODUCTION"),
        ("realm", ""),
        ("owner_hash", "bad"),
        ("tenant_id", ""),
        ("subject_id", ""),
        ("admission_sha256", "short"),
    ] {
        let mut f = Fixture::new();
        if let ValueData::Object(o) = &mut f.1 {
            o.insert(key.into(), value.into());
        }
        assert!(ReadHost::load(&f.write()).is_err(), "{key}");
    }
    let f = Fixture::new();
    let mut host = ReadHost::load(&f.write()).unwrap();
    let job = SkillExecutionJob::from_data(&f.2, runner_limits()).unwrap();
    host.job_hash = digest(&job.to_bytes());
    host.tenant_id = "other-tenant".into();
    assert_eq!(host.execute(&job).unwrap_err().0, RunnerErrorKind::Identity);
    host.tenant_id = "test-tenant".into();
    host.subject_id = "other-subject".into();
    assert_eq!(host.execute(&job).unwrap_err().0, RunnerErrorKind::Identity);
}

#[test]
fn verified_dependency_views_must_select_exactly_one_read_skill() {
    let f = Fixture::new();
    let host = ReadHost::load(&f.write()).unwrap();
    let original = host.skills.values().next().unwrap().as_ref().clone();
    assert!(select(&[&original], PACKAGE, &host.catalog).is_ok());
    assert!(select(&[], PACKAGE, &host.catalog).is_err());
    assert!(select(&[&original, &original], PACKAGE, &host.catalog).is_err());
    assert!(select(&[&original], "wrong-package", &host.catalog).is_err());
    let empty = nsl_contract::ToolContractCatalog::new(vec![]).unwrap();
    assert!(select(&[&original], PACKAGE, &empty).is_err());
    let mut wrong_version = original.clone();
    wrong_version.skill_version = "2.0.0".into();
    assert!(select(&[&wrong_version], PACKAGE, &host.catalog).is_err());
    let mut wrong_semantic = original.clone();
    wrong_semantic.semantic_hash = PayloadHash::from_digest([0; 32]);
    assert!(select(&[&wrong_semantic], PACKAGE, &host.catalog).is_err());
    let l = runner_limits();
    let mut write = nsl_ir::NsoCodec::decode(
        include_bytes!("d04.nso"),
        NsoLimits {
            max_bytes: l.json.max_bytes,
            max_depth: l.json.max_depth,
            max_nodes: l.json.max_nodes,
        },
    )
    .unwrap();
    write.skill_id = SKILL.into();
    write.skill_version = VERSION.into();
    write.semantic_hash = original.semantic_hash;
    assert!(select(&[&write], PACKAGE, &host.catalog).is_err());
    assert!(read_contract(CONTRACT, "wrong:scope").is_err());
    assert!(read_contract("wrong-hash", "project:work-code:read").is_err());
    assert!(read_contract(CONTRACT, "project:work-code:read").is_ok());
}

#[test]
fn invalid_verification_keys_and_extra_read_contract_are_denied() {
    let mut f = Fixture::new();
    if let ValueData::Object(o) = &mut f.1 {
        o.insert(
            "verification_keys".into(),
            ValueData::Object(BTreeMap::from([(
                "release:nex-mybee-m1-checkpoint-2026-11-v3".into(),
                "00".repeat(32).as_str().into(),
            )])),
        );
    }
    assert!(ReadHost::load(&f.write()).is_err());
    let f = Fixture::new();
    let mut data = document(&fs::read(f.0.join("catalog.json")).unwrap()).unwrap();
    if let ValueData::Object(o) = &mut data
        && let ValueData::Array(rows) = o.get_mut("tools").unwrap()
    {
        let mut other = rows[0].clone();
        if let ValueData::Object(o) = &mut other {
            o.insert("tool_id".into(), "OTHER.READ".into());
        }
        rows.push(other);
    }
    fs::write(f.0.join("catalog.json"), canonical_json(&data).unwrap()).unwrap();
    assert!(ReadHost::load(&f.write()).is_err());
    if let ValueData::Object(o) = &mut data
        && let ValueData::Array(rows) = o.get_mut("tools").unwrap()
    {
        rows.clear();
    }
    fs::write(f.0.join("catalog.json"), canonical_json(&data).unwrap()).unwrap();
    assert!(ReadHost::load(&f.write()).is_err());
}
