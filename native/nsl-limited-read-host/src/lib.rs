#![forbid(unsafe_code)]
//! Exact D12 READ Primary boundary; production admission remains disabled.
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
pub const SKILL: &str = "MYBEE.D12.PROJECT_WORK_CODE_CONTEXT";
pub const VERSION: &str = "1.0.0";
pub const SEMANTIC: &str =
    "sha256:a3f4e3d97e646f5e7c8f7957cb1981fbabdc019b379c565c9d7759bfcd8fd13e";
pub const PACKAGE: &str = "sha256:a2397cc11559d882e11bfaaa4ecf742ab965158b1cbcebb8dc32bf0eaf477b9c";
pub const CONTRACT: &str =
    "sha256:50990f91b45cecaca6897f57aa2b936e62519dfb19a8c4de8b164420d0c93cb5";
pub const TOOL: &str = "PROJECT.WORK_CODE_SET.GET";
pub struct ReadHost {
    owner_hash: String,
    tenant_id: String,
    subject_id: String,
    admission_sha256: String,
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
                "owner_hash",
                "tenant_id",
                "subject_id",
                "admission_sha256",
                "realm",
            ],
            &[],
        )?;
        if string(&o["format"])? != "NEX-NSL-LIMITED-READ-HOST"
            || string(&o["schema_version"])? != "1.0"
        {
            return Err(bad());
        }
        if string(&o["realm"])? != "REHEARSAL" {
            return Err(bad());
        }
        for key in ["owner_hash", "job_hash", "context_projection_hash"] {
            string(&o[key])?.parse::<PayloadHash>().map_err(|_| bad())?;
        }
        if string(&o["tenant_id"])?.is_empty() || string(&o["subject_id"])?.is_empty() {
            return Err(bad());
        }
        unhex(string(&o["admission_sha256"])?)?;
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
        let package_bytes = asset(&root, string(&o["package"])?)?;
        if digest(&package_bytes)
            != "sha256:599b18f6f458cbf42e9d5ed973877b60dd6e8b8f966b53a34f47715c2d3a5b70"
        {
            return Err(bad());
        }
        let package = NspVerifier::new(NspVerificationPolicy::production(), limits, Some(&keys))
            .verify(&package_bytes)
            .map_err(|_| bad())?;
        let catalog_data = document(&asset(&root, string(&o["catalog"])?)?)?;
        ensure_no_credential_material(&catalog_data).map_err(|_| bad())?;
        let catalog = catalog(&catalog_data)?;
        if array(&object(&catalog_data)?["tools"])?.len() != 1 {
            return Err(bad());
        }
        let members: Vec<_> = package.skills().iter().map(|m| m.skill()).collect();
        let skills = select(&members, package.package_hash(), &catalog)?;
        Ok(Self {
            owner_hash: string(&o["owner_hash"])?.into(),
            tenant_id: string(&o["tenant_id"])?.into(),
            subject_id: string(&o["subject_id"])?.into(),
            admission_sha256: string(&o["admission_sha256"])?.into(),
            skills,
            catalog,
            address,
            nonce,
            job_hash: string(&o["job_hash"])?.into(),
            context_hash: string(&o["context_projection_hash"])?.into(),
        })
    }
}

fn read_contract(hash: &str, scope: &str) -> HResult<()> {
    if hash != CONTRACT || scope != "project:work-code:read" {
        return Err(bad());
    }
    Ok(())
}

fn select(
    members: &[&nsl_ir::SkillObject],
    package: &str,
    catalog: &nsl_contract::ToolContractCatalog,
) -> HResult<BTreeMap<(String, String), Arc<nsl_ir::SkillObject>>> {
    if package != PACKAGE {
        return Err(bad());
    }
    let contract = catalog.resolve(TOOL, VERSION).map_err(|_| bad())?;
    read_contract(
        contract.contract_hash().map_err(|_| bad())?.as_str(),
        contract.required_scope(),
    )?;
    let mut skills = BTreeMap::new();
    for s in members {
        if s.skill_id != SKILL || s.skill_version != VERSION {
            continue;
        }
        if s.semantic_hash.as_str() != SEMANTIC || nsl_trust::contains_write(s) {
            return Err(RunnerError(RunnerErrorKind::Unavailable));
        }
        if skills
            .insert(
                (s.skill_id.clone(), s.skill_version.clone()),
                Arc::new((*s).clone()),
            )
            .is_some()
        {
            return Err(bad());
        }
    }
    if skills.len() != 1 {
        return Err(bad());
    }
    Ok(skills)
}

impl JobHost for ReadHost {
    fn execute(&self, job: &SkillExecutionJob) -> HResult<ExecutionResult> {
        if digest(&job.to_bytes()) != self.job_hash {
            return Err(RunnerError(RunnerErrorKind::Identity));
        }
        let s = job.spec();
        let wire = job.to_data();
        let principal = object(&object(&wire)?["principal"])?;
        if string(&principal["tenant_id"])? != self.tenant_id
            || string(&principal["subject_id"])? != self.subject_id
        {
            return Err(RunnerError(RunnerErrorKind::Identity));
        }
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
            .block_on(async {
                broker::authorize(
                    self.address,
                    &self.nonce,
                    &self.job_hash,
                    &self.owner_hash,
                    &self.admission_sha256,
                )
                .await?;
                RuntimeEngine::new(&self.catalog, &tools, &auth, &measurements, options)
                    .execute(skill.clone(), request)
                    .await
                    .map_err(|_| bad())
            })
            .map_err(|_| RunnerError(RunnerErrorKind::Runtime))
    }
}

#[cfg(test)]
#[path = "../tests/unit.rs"]
mod tests;
