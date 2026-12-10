# R14-S02 prerequisite — isolated GB2 unit inputs

The baseline `10a2b1ab640fc9a4184f1b69aa608aab909f54ed` unit suite reads
untracked historical `reports/live` files. A clean archive of that baseline
reproduces `FileNotFoundError` before the intended assertions. The R14-S02
READ host exposed this pre-existing setup dependency when the full Checkpoint
Gate was executed. The user explicitly approved a separate test-only repair.

Selected unit modules now opt in to `gb2_unit_inputs.py`. A session-scoped
factory constructs deterministic synthetic audit/freeze/calibration bindings
and writes inputs only under pytest's temporary directory. Per-test path
patches use an independently owned MonkeyPatch context, so a test's own
`monkeypatch.undo()` cannot remove the fixture's bindings. Output paths,
production validators, provider ports, reference designs and original live
reports remain unchanged. No repository `reports/live` input is fabricated.

The model-artifact placeholder is explicitly unadmitted and is rejected by the
real production admission function. Only existing tests that replace that port
consume it. The canonical profile and fresh dataset retain their actual
validation and hashing rules with separately rebound synthetic input designs.
One-shot tests retain pre-provider reservation, one-attempt limits, terminal
receipts, error and replay assertions; mock providers remain explicit.

Baseline maintenance uses existing synthetic operator-review test builders to
construct a separate closure/policy pair. The committed production policy's
integrity test still reads the original file. A new negative test verifies
that the synthetic closure cannot substitute for that committed policy.

This is unit regression infrastructure, not historical provider observations,
operator authorization, live HOLDOUT acceptance or production cutover evidence.
No production requirement is reclassified and no coverage threshold is reduced.
The unchanged Platform Checkpoint Gate and focused fixture tests are required
before the prerequisite and R14-S02 source commits are published.

The clean regression also exposed two developer-specific
`/home/tprover/2608_nsl` test input paths. Those tests now use a repository-local
reference directory containing the eight original admitted example files.
Each byte was checked against the unchanged product/demo bundle locks and exact
NSL source `d53658ec2ab0b42e995fe0ebe80badd53218feec`; provenance and per-file
SHA-256 are recorded beside the reference inputs. These are original admitted
artifacts, separate from the synthetic GB2 documents. Runtime manifests,
production source paths and digest admission checks are unchanged. Binary Git
attributes preserve the reference bytes on Windows; the existing dataset's
raw digest input is also checked out with LF.

The original local CPython 3.12.3 links SQLite 3.31.1, which rejects the existing
conversation journal's `UPDATE ... RETURNING`. A separate Platform validation
venv uses installed CPython 3.12.15 / SQLite 3.53.1 with the identical resolved
package versions and exact admitted wheel. Its RETURNING smoke and all 19
conversation journal tests pass. The Oracle environment is untouched. Hosted
qualification retains its existing CPython 3.12.16 Linux / 3.12.10 Windows pins.

The complete regression reached 23,262 passes with one remaining P8 closure
unit failure: that test expected closure evaluation failure but relied on an
author's existing default release reports to get past input loading. It now
binds the existing synthetic `_reports()` data to temporary default report
paths, with explicit temporary JUnit/coverage/output files. Its original
`p8_demo_s12_closure_failed` assertion is preserved; missing runbook and
registration still block closure. Production loader/evaluation behavior and
all malformed-input checks remain unchanged.


Qualification: the unchanged Platform Checkpoint Gate passes all six commands.
The complete regression is **23,265 passed / 0 failed / 192 protected skips**
in 1,203.15 seconds. Aggregate service/provider coverage is **98.27% statement /
96.76% branch**. All changed runtime scopes satisfy the existing per-file
95% / 94% contract. Contract validation covers 274 schemas, 320 positive
examples, 260 negative examples and 10 OpenAPI files. Journey and product
architecture audits have zero findings. Protected PostgreSQL/live acceptance
is not claimed by these skips. `git diff --check` passes.
