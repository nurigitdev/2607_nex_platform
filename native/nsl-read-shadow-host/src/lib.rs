#![forbid(unsafe_code)]
//! Platform-owned READ transport around immutable NSL Runtime 8352c9e.
mod broker;
mod catalog;
use catalog::*;
use nsl_cli::{JobHost, RunnerError, RunnerErrorKind, runner_limits};
use nsl_core::*;
use nsl_integration::SkillExecutionJob;
use nsl_ir::NsoLimits;
use nsl_package::*;
use nsl_runtime::*;
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    fs,
    io::Read,
    path::{Path, PathBuf},
    sync::Arc,
};
pub type HResult<T> = Result<T, RunnerError>;
pub fn bad() -> RunnerError {
    RunnerError(RunnerErrorKind::Configuration)
}
pub fn digest(raw: &[u8]) -> String {
    PayloadHash::from_digest(Sha256::digest(raw).into()).to_string()
}
pub fn document(raw: &[u8]) -> HResult<ValueData> {
    parse_json_with_limits(raw, runner_limits().json).map_err(|_| bad())
}
fn reparse(meta: &fs::Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        meta.file_attributes() & 0x400 != 0
    }
    #[cfg(not(windows))]
    {
        meta.file_type().is_symlink()
    }
}
fn bounded_file(path: &Path, max: usize) -> HResult<Vec<u8>> {
    let meta = fs::symlink_metadata(path).map_err(|_| bad())?;
    if !meta.is_file() || meta.len() > max as u64 || reparse(&meta) {
        return Err(bad());
    }
    let mut bytes = vec![];
    fs::File::open(path)
        .map_err(|_| bad())?
        .take(max as u64 + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| bad())?;
    if bytes.is_empty() || bytes.len() > max {
        return Err(bad());
    }
    Ok(bytes)
}
fn asset(root: &Path, name: &str) -> HResult<Vec<u8>> {
    if name.is_empty()
        || name.len() > 1024
        || name.contains(['\\', ':'])
        || name.starts_with('/')
        || name
            .split('/')
            .any(|p| p.is_empty() || p == "." || p == "..")
    {
        return Err(bad());
    }
    let path = root.join(name);
    let mut prefix = root.to_path_buf();
    for part in name.split('/') {
        prefix.push(part);
        if reparse(&fs::symlink_metadata(&prefix).map_err(|_| bad())?) {
            return Err(bad());
        }
    }
    if !path.canonicalize().map_err(|_| bad())?.starts_with(root) {
        return Err(bad());
    }
    bounded_file(&path, 8_388_608)
}
fn unhex(s: &str) -> HResult<Vec<u8>> {
    if s.len() != 64 || !s.bytes().all(|c| c.is_ascii_hexdigit()) {
        return Err(bad());
    }
    s.as_bytes()
        .as_chunks::<2>()
        .0
        .iter()
        .map(|c| {
            u8::from_str_radix(std::str::from_utf8(c).map_err(|_| bad())?, 16).map_err(|_| bad())
        })
        .collect()
}
pub struct ReadHost {
    skills: BTreeMap<(String, String), Arc<nsl_ir::SkillObject>>,
    catalog: nsl_contract::ToolContractCatalog,
    address: std::net::SocketAddr,
    nonce: String,
    job_hash: String,
    context_hash: String,
}
impl ReadHost {
    pub fn load(path: &Path) -> HResult<Self> {
        let root: PathBuf = path
            .parent()
            .ok_or_else(bad)?
            .canonicalize()
            .map_err(|_| bad())?;
        let data = document(&bounded_file(path, 1_048_576)?)?;
        let o = exact(
            &data,
            &[
                "format",
                "schema_version",
                "package",
                "catalog",
                "verification_keys",
                "broker_address",
                "session_nonce",
                "job_hash",
                "context_projection_hash",
            ],
            &[],
        )?;
        if string(&o["format"])? != "NEX-NSL-PLATFORM-READ-HOST"
            || string(&o["schema_version"])? != "1.0"
        {
            return Err(bad());
        }
        let address: std::net::SocketAddr =
            string(&o["broker_address"])?.parse().map_err(|_| bad())?;
        if !matches!(address.ip(),std::net::IpAddr::V4(ip)if ip==std::net::Ipv4Addr::LOCALHOST)
            || address.port() == 0
        {
            return Err(bad());
        }
        let nonce = string(&o["session_nonce"])?.to_owned();
        unhex(&nonce)?;
        let mut keys = BTreeMap::new();
        for (id, key) in object(&o["verification_keys"])? {
            keys.insert(id.clone(), unhex(string(key)?)?);
        }
        let keys = Ed25519TrustStore::new(keys).map_err(|_| bad())?;
        let l = runner_limits();
        let limits = NspCodecLimits {
            archive: NspLimits {
                max_package_bytes: l.json.max_bytes,
                max_members: 128,
                max_member_bytes: l.json.max_bytes,
                max_total_uncompressed_bytes: l.json.max_bytes,
            },
            manifest: l.json,
            nso: NsoLimits {
                max_bytes: l.json.max_bytes,
                max_depth: l.json.max_depth,
                max_nodes: l.json.max_nodes,
            },
        };
        let package = NspVerifier::new(NspVerificationPolicy::production(), limits, Some(&keys))
            .verify(&asset(&root, string(&o["package"])?)?)
            .map_err(|_| bad())?;
        let catalog_data = document(&asset(&root, string(&o["catalog"])?)?)?;
        ensure_no_credential_material(&catalog_data).map_err(|_| bad())?;
        let catalog = catalog(&catalog_data)?;
        let mut skills = BTreeMap::new();
        for member in package.skills() {
            let s = member.skill();
            if nsl_trust::contains_write(s) {
                return Err(RunnerError(RunnerErrorKind::Unavailable));
            }
            skills.insert(
                (s.skill_id.clone(), s.skill_version.clone()),
                Arc::new(s.clone()),
            );
        }
        Ok(Self {
            skills,
            catalog,
            address,
            nonce,
            job_hash: string(&o["job_hash"])?.into(),
            context_hash: string(&o["context_projection_hash"])?.into(),
        })
    }
}
impl JobHost for ReadHost {
    fn execute(&self, job: &SkillExecutionJob) -> HResult<ExecutionResult> {
        if digest(&job.to_bytes()) != self.job_hash {
            return Err(RunnerError(RunnerErrorKind::Identity));
        }
        let s = job.spec();
        let skill = self
            .skills
            .get(&(s.skill_id.clone(), s.skill_version.clone()))
            .ok_or(RunnerError(RunnerErrorKind::Resolution))?;
        if skill.semantic_hash.as_str() != s.expected_semantic_hash {
            return Err(RunnerError(RunnerErrorKind::Identity));
        }
        let request = job
            .to_runtime_request()
            .map_err(|_| RunnerError(RunnerErrorKind::Job))?;
        let tools = broker::ReadBroker {
            catalog: &self.catalog,
            address: self.address,
            nonce: &self.nonce,
            job_hash: &self.job_hash,
            context_hash: &self.context_hash,
        };
        let auth = StaticReadAuthorizer::default();
        let measurements = InMemoryToolMeasurementSink::default();
        let l = runner_limits();
        let options = RuntimeOptions {
            nso_limits: NsoLimits {
                max_bytes: l.json.max_bytes,
                max_depth: l.json.max_depth,
                max_nodes: l.json.max_nodes,
            },
            max_decimal_bytes: l.max_decimal_bytes,
            environment: RuntimeEnvironment::Production,
        };
        tokio::runtime::Builder::new_current_thread()
            .enable_time()
            .build()
            .map_err(|_| bad())?
            .block_on(
                RuntimeEngine::new(&self.catalog, &tools, &auth, &measurements, options)
                    .execute(skill.clone(), request),
            )
            .map_err(|_| RunnerError(RunnerErrorKind::Runtime))
    }
}

#[cfg(test)]
#[path = "../tests/unit.rs"]
mod tests;
