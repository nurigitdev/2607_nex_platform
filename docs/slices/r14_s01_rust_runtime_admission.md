# R14-S01 — Platform Rust Runtime Admission

This Slice adds an exact, immutable admission entry for the frozen NSL Rust
v0.2.1 candidate. The owning boundary is the Platform deployment command; no
service, database, API, worker startup or runtime selection changes.

## Frozen identity

| Input | Identity |
| --- | --- |
| NSL repository | `nurigitdev/2608_nsl` |
| Runtime bundle source | `8352c9eefd89d28ca242198fc2d14316a342b5fd` |
| Runtime source tree | `dd7653766cf3f7ade750cc3369aa8d91ca55e679` |
| Rust toolchain | `1.99.1` |
| Cargo.lock SHA-256 | `851c8d351ab34bd3327f706c6e461bb1689bc0e91a004cab7ba2b66023010837` |
| Python Behavioral Oracle | `28a949ec96581cbdc52c8133527b23bb5b72ee0a` |
| Parity freeze commit | `3100ccf58ff70658e3bc08f4670af2f9895ad8ae` |
| Parity lock SHA-256 | `0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074` |
| Compatibility corpus SHA-256 | `b81e93a5987554185d70f1d1b85081b53c83b395adaade8d7400a20fa6f77385` |

The [new admission entry](../../deployment/locks/nsl-rust-v0.2.1-8352c9eefd89d28ca242198fc2d14316a342b5fd.json)
binds both `x86_64-unknown-linux-gnu` and `x86_64-pc-windows-msvc`, including
their binary filename/size/SHA-256, manifest digest, transport TAR and artifact
ZIP digests, build environment and target ABI. It retains implementation,
language, IR, profile and public wire versions as distinct fields.

The [reference directory](../../deployment/locks/rust/8352c9eefd89d28ca242198fc2d14316a342b5fd)
contains exact copies of the frozen parity lock, both original manifests and
the corpus manifest. Paths inside the copied NSL lock refer to the NSL
repository at the pinned commits. The original lock continues to describe the
R13 freeze's historical state; it is not rewritten to record later admission.
The Linux candidate retains its approved glibc 2.31 / Ubuntu 20.04 baseline.

## Admission boundary

`scripts/deployment/admit_nsl_rust_bundle.py` checks the pinned parity lock and
reference bytes before trusting their fields. Full bundle admission requires
both exact target directories, four regular members in each directory, exact
manifest and checksum bytes, and matching binary and corpus digests. Links,
missing/extra members, changed targets, versions and digests are rejected.
Metadata is bounded to 2 MiB and 64 JSON container levels; binary input is
bounded to 128 MiB. Duplicate JSON fields, invalid UTF-8 and nonfinite numbers
are rejected. Errors do not echo input contents or local paths.

The entry is published with exclusive creation. An existing entry, including
one with identical bytes, cannot be overwritten. Verification compares the
entire record with the frozen reference projection, retaining JSON type
distinctions such as `false` versus `0`.

```text
python -I -B scripts/deployment/admit_nsl_rust_bundle.py
python -I -B scripts/deployment/admit_nsl_rust_bundle.py --bundle-root <root>
```

`<root>` contains both target directories, each holding the four original
bundle members. `--write-lock` explicitly creates the new entry only after
both bundles pass verification. It fails if the entry already exists.
This command validates admission inputs; it never executes a binary/provider.

## Historical Python admission

The v0.1, v0.2.0 and v0.2.1 Python wheel locks remain byte-identical. The
Platform-admitted v0.2.1 Python wheel is the historical `d53658e` artifact,
whose SHA-256 is
`a89ce5fde1a32749565ba0906a2f1faf1d440ff6db2dfc07c0b2a581378507cb`.
It is distinct from the Behavioral Oracle `28a949e` wheel retained by the
Rust parity lock. Neither identity replaces the other.

The initial Platform regression attempt stopped during collection because the
isolated Platform virtual environment lacked `nsl`. After user approval, the
historical wheel was rebuilt from two independent Git archives of exact source
`d53658ec2ab0b42e995fe0ebe80badd53218feec`, tree
`e16863f483bd6b9e2e1503de9baaf0f58cb15521`, with build `1.2.2.post1`,
setuptools `75.8.2`, wheel `0.45.1` and cryptography `46.0.7`. Both 194,319-byte
wheels matched the admitted SHA-256 before one was installed with `--no-deps`
into the isolated Platform environment. No wheel lock was regenerated.

## Verification and traceability

The local Platform Slice Gate command is:

```text
PYTHON_BIN=<platform-venv-python> scripts/quality/run_slice_gate.sh \
  --service platform \
  --test tests/test_r14_s01_rust_runtime_admission.py \
  --coverage-target scripts/deployment/admit_nsl_rust_bundle.py
```

It selects the existing complete Platform service profile plus the focused
admission tests, enforces the unchanged per-file 95% statement / 94% branch
thresholds, and runs the existing contract and architecture/journey audits.
Runtime provider authorization and live execution remain outside this Slice.
The final local result is **441 passed / 8 protected PostgreSQL skips**, with
**98.78%** statement and **97.30%** branch coverage for the changed command.
All six gate commands pass in 75.624 seconds: contract validation covers 274
schemas, 320 positive examples, 260 negative examples and 10 OpenAPI files;
Journey and product-dependency audits have zero findings. The focused admission
suite contains 13 passing tests. The protected skips do not claim PostgreSQL
or live-provider E2E acceptance.
The additional `NSL Rust Candidate Admission` workflow validates the exact
record and focused negative controls on Linux and Windows. Synthetic bundles
exercise binary rejection in these unit tests; the local admission command
also verifies both actual original Rust bundles. Original binary execution
smokes remain bound to the frozen R13 bundle evidence.

The unchanged native inputs are revalidated by the
[Rust quality run](https://github.com/nurigitdev/2608_nsl/actions/runs/48432224162)
and [Python quality run](https://github.com/nurigitdev/2608_nsl/actions/runs/48432228265).
Rust's qualified coverage is 22,532/22,759 executable lines (**99.00%**, the
approved Linux LLVM statement proxy) and 3,084/3,146 branches (**98.03%**), with
zero LLVM warnings and identical portable producer inputs on both stable hosts.
The NSL local Python quality invocation ran once for R14-S01: 2,391 tests,
**99.28%** statement and **98.11%** branch coverage.

| Requirement | Status / Slice | Verification and scope |
| --- | --- | --- |
| NSL-RUST-ART-001, NSL-RUST-ART-002, NSL-RUST-ART-003 | VERIFIED / R14-S01 | Exact source/build/dependency/binary/version/corpus record and bundle tests |
| NSL-RUST-ART-004 | VERIFIED / R14-S01 | Binary/manifest tampering rejection before registration; both actual bundles checked |
| NSL-RUST-ART-005 | VERIFIED / R14-S01 | Exclusive publication and duplicate/invalid-record tests; additive entry |
| NSL-RUST-ART-006 | VERIFIED / R14-S01 | Three original wheel-lock byte hashes; exact historical wheel install receipt |
| NSL-RUST-ART-007 | PRESERVED / R14-S01 | Original source/build/artifact identities and R13 reproduction evidence retained |

Reports remain in ignored `reports/`. READ Shadow, WRITE Shadow, protected E2E,
Production Primary selection and Python retirement are subsequent Slices.
