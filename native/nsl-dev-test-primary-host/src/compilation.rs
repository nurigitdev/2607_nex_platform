//! Explicit bounded native compilation; caller supplies logical sources/limits.
use crate::{HResult, HostError, bad, data::*, integer, obj};
use nsl_compiler::includes::{IncludeError, IncludeOptions, IncludeResolveError, IncludeResolver};
use nsl_compiler::{CompileError, CompilerOptions, NslCompiler};
use nsl_core::*;
use nsl_ir::NsoLimits;
use nsl_source::{
    LexerError, ParseError, ParseLimits, SourceFile, SourceId, SourcePosition, SourceSpan,
};
use std::collections::BTreeMap;

struct Sources(BTreeMap<String, SourceFile>);
impl IncludeResolver for Sources {
    fn resolve(&self, _: &SourceFile, path: &str) -> Result<SourceFile, IncludeResolveError> {
        self.0.get(path).cloned().ok_or(IncludeResolveError)
    }
}
fn position(p: SourcePosition) -> HResult<ValueData> {
    Ok(obj([
        (
            "offset",
            ValueData::Number(p.offset().to_string().parse().map_err(|_| bad())?),
        ),
        (
            "line",
            ValueData::Number(p.line().to_string().parse().map_err(|_| bad())?),
        ),
        (
            "column",
            ValueData::Number(p.column().to_string().parse().map_err(|_| bad())?),
        ),
    ]))
}
fn span(s: &SourceSpan) -> HResult<ValueData> {
    Ok(obj([
        ("source_id", s.source_id().as_str().into()),
        ("start", position(s.start())?),
        ("end", position(s.end())?),
    ]))
}
pub fn compile(v: &ValueData) -> HResult<ValueData> {
    let o = exact(
        v,
        &[
            "format",
            "schema_version",
            "source_id",
            "logical_path",
            "source",
            "includes",
            "catalog",
            "limits",
        ],
        &[],
    )?;
    if text(o, "schema_version")? != "1.0" {
        return Err(bad());
    }
    // SourceFile text is compiler input; published diagnostics are redacted.
    // Metadata/catalog still use the ordinary credential prohibition.
    let metadata = ValueData::Object(
        o.iter()
            .filter(|(k, _)| !matches!(k.as_str(), "source" | "includes"))
            .map(|(k, v)| (k.clone(), v.clone()))
            .collect(),
    );
    ensure_no_credential_material(&metadata).map_err(|_| HostError("$.compile.credentials"))?;
    let l = exact(
        &o["limits"],
        &[
            "max_nesting",
            "max_bytes",
            "max_depth",
            "max_nodes",
            "max_include_depth",
            "max_include_files",
            "max_source_bytes",
        ],
        &[],
    )?;
    let n = |k: &str| -> HResult<usize> { integer(&l[k])?.as_str().parse().map_err(|_| bad()) };
    let limits = NsoLimits {
        max_bytes: n("max_bytes")?,
        max_depth: n("max_depth")?,
        max_nodes: n("max_nodes")?,
    };
    if n("max_nesting")? > 16
        || limits.max_bytes > 8_388_608
        || limits.max_depth > 128
        || limits.max_nodes > 100_000
        || n("max_source_bytes")? > 10_485_760
        || n("max_include_depth")? > 16
        || n("max_include_files")? > 100
    {
        return Err(HostError("$.compile.limits"));
    }
    let source = SourceFile::new(
        SourceId::new(&text(o, "source_id")?).map_err(|_| bad())?,
        &text(o, "logical_path")?,
        &text(o, "source")?,
    )
    .map_err(|_| HostError("$.compile.source"))?;
    if text(o, "source")?.len() > n("max_source_bytes")? {
        return Err(HostError("$.compile.source_bytes"));
    }
    let mut sources = BTreeMap::new();
    for (path, v) in object(&o["includes"])? {
        let file = exact(v, &["source_id", "source"], &[])?;
        sources.insert(
            path.clone(),
            SourceFile::new(
                SourceId::new(&text(file, "source_id")?).map_err(|_| bad())?,
                path,
                &text(file, "source")?,
            )
            .map_err(|_| bad())?,
        );
    }
    let catalog = catalog(&o["catalog"])?;
    let resolver = Sources(sources);
    let options = CompilerOptions {
        parse_limits: ParseLimits {
            max_nesting: n("max_nesting")?,
        },
        include_options: IncludeOptions {
            include_root: ".".into(),
            max_include_depth: n("max_include_depth")?,
            max_include_files: n("max_include_files")?,
            max_total_source_bytes: n("max_source_bytes")?,
        },
        nso_limits: limits,
    };
    let result = NslCompiler::new(&catalog, options)
        .with_include_resolver(&resolver)
        .compile(source);
    match result {
        Ok(r) => Ok(obj([
            ("compiled", ValueData::Bool(true)),
            (
                "nso_hex",
                ValueData::String(r.nso_bytes.iter().map(|b| format!("{b:02x}")).collect()),
            ),
            (
                "semantic_hash",
                ValueData::String(r.semantic_hash.to_string()),
            ),
            (
                "source_bundle_hash",
                ValueData::String(r.source_bundle_hash.to_string()),
            ),
        ])),
        Err(e) => {
            let diagnostic = error_data(&e)?;
            Ok(obj([
                ("compiled", ValueData::Bool(false)),
                ("diagnostic", diagnostic),
                ("path", "$.compile".into()),
            ]))
        }
    }
}

fn error_data(e: &CompileError) -> HResult<ValueData> {
    if let Some(d) = e.diagnostic() {
        return Ok(obj([
            ("code", d.code.into()),
            ("phase", d.phase.into()),
            ("span", span(&d.span)?),
            ("message", ValueData::String(redact_text(&d.message))),
            (
                "logical_path",
                d.logical_path
                    .map_or(ValueData::Null, |s| ValueData::String(redact_text(&s))),
            ),
            (
                "snippet",
                d.snippet
                    .map_or(ValueData::Null, |s| ValueData::String(redact_text(&s))),
            ),
        ]));
    }
    let mut code = None;
    let mut phase = "COMPILER";
    let mut location = None;
    let mut path = None;
    let parse = match e {
        CompileError::Parse(p) => Some(p),
        CompileError::Include(IncludeError::Parse {
            error,
            logical_path,
        }) => {
            path = Some(logical_path.as_str());
            Some(error)
        }
        CompileError::Include(IncludeError::Diagnostic(d)) => {
            code = Some(d.kind.code());
            phase = "INCLUDE";
            location = d.span.clone();
            path = Some(&d.logical_path);
            None
        }
        CompileError::Include(IncludeError::IdentityConflict(d)) => {
            phase = "INCLUDE";
            location = Some(d.span.clone());
            None
        }
        CompileError::OutputLimit(d) => {
            location = Some(d.span.clone());
            None
        }
        _ => None,
    };
    if let Some(p) = parse {
        phase = "PARSER";
        match p {
            ParseError::Diagnostic(d) => {
                code = Some(d.kind.code());
                location = Some(d.span.clone())
            }
            ParseError::Numeric(d) => location = Some(d.span.clone()),
            ParseError::Nesting(d) => location = Some(d.span.clone()),
            ParseError::Lexer(l) => {
                phase = "LEXER";
                let point = match l {
                    LexerError::Diagnostic(d) => {
                        code = Some(d.kind.code());
                        Some((d.source_id.clone(), d.position))
                    }
                    LexerError::Header(d) => {
                        code = Some(d.kind.code());
                        Some((d.source_id.clone(), d.position))
                    }
                    LexerError::Duration(d) => {
                        location = Some(d.span.clone());
                        None
                    }
                };
                if let Some((id, p)) = point {
                    location = Some(SourceSpan::new(id, p, p).map_err(|_| bad())?)
                }
            }
        }
    }
    Ok(obj([
        ("code", code.map_or(ValueData::Null, ValueData::from)),
        ("phase", phase.into()),
        (
            "span",
            location
                .as_ref()
                .map(span)
                .transpose()?
                .unwrap_or(ValueData::Null),
        ),
        ("message", ValueData::String(redact_text(&e.to_string()))),
        (
            "logical_path",
            path.map_or(ValueData::Null, |s| ValueData::String(redact_text(s))),
        ),
        ("snippet", ValueData::Null),
    ]))
}
