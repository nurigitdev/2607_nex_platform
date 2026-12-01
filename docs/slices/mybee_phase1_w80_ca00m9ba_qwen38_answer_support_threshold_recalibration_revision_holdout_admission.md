# W80-CA00M.9B-A Qwen3.8 Answer-Support Threshold Recalibration and Revision Holdout Admission

**Status:** CLOSED / LIVE HOLDOUT PASS / SHADOW CANARY PASS / INSTALLED ACCEPTANCE PASS

**Parent:** W80-CA00M.9B

**Resume target:** W80-CA00M.9 Installed Administration Live Journey

## Boundary

This corrective Slice admits the canonical `Qwen3.8-Flash-Next` generation
revision for the CX answer-support evaluator without reusing a threshold selected
for the historical Qwen3.5 revision. It does not alter request semantics, score
semantics, the primary retrieval decision, or any database schema.

The admitted provider identity is:

- alias: `general-llm-default`
- model revision: `hf:fc694b54fb0174e0913e6adf86691ef85a4ead47`
- deployment: `dgx-qwen3-8-flash-next-9111`
- request profile: `s136-answer-support-generation-json-v1`
- score semantics: `bounded-ordinal-answer-support-v1`

## Calibration Freeze

The new threshold was selected from the existing CALIBRATION partition only.

- packages: `160`
- candidates: `640`
- collection hash: `sha256:431b9a8ae62a65cc5ace60a1c4c0fb506cb57d1fd3f335a0107196c60742f98c`
- canonical scoring profile hash: `sha256:495bbc63c50affddd70e90c97fc27655c94c5eeabf890a5f13f5c2df5f90a31e`
- selected threshold: `0.64046875`
- balanced accuracy / READY F1 / READY recall: `1.0 / 1.0 / 1.0`
- false-READY rate: `0.0`

The scoring profile hash and runtime activation profile hash are separate
identities. The former binds feature semantics and weights; the latter binds the
admitted revision, threshold, and HOLDOUT evidence. Mixing those identities was
the cause of the first supplement evaluation failure and is now rejected by the
contract.

## One-Shot HOLDOUT

Two earlier authorizations remain immutable historical evidence:

1. the original v4 HOLDOUT completed all provider calls but was terminal
   `INCONCLUSIVE` at provider evaluation;
2. supplement v1 completed all calls but exposed the scoring-profile/runtime-
   profile identity mismatch and was terminal `INCONCLUSIVE`.

Neither authorization was replayed. A new blind supplement v2 was authored and
admitted before execution.

- dataset ID: `w80-ca00m9ba-qwen38-answer-support-revision-holdout-v2`
- file digest: `sha256:83ccd0f289d889b09203f602744539bee42682506aa657d7234a11309e48c9d3`
- semantic digest: `sha256:f4d8b94956e9a57cc721961a0558698bc231dd0241007e23f4552b8337010b4f`
- packages / candidates: `40 / 160`
- provider calls: `40 / 40`, concurrency `1`
- fixed threshold: `0.64046875`
- false-READY rate: `0.0`
- READY recall / READY F1 / balanced accuracy: `0.8 / 0.88888889 / 0.9`
- package AUC: `0.98`
- receipt status / attempt: `PASS / 1`
- receipt hash: `sha256:30f5502a105e45600915dd7e3da1925a10bf620522e6dc799f105c90b9495b5b`

The HOLDOUT performed no threshold or profile reselection. The approved static
admission hash is
`sha256:0c40e9121de80125a4e5a729a4e1b5d2c4fb6984a71613b628f375a26dfc90f3`.

## Runtime Admission

`NEX_CX_ANSWER_SUPPORT_PROVIDER_REVISION_ADMISSION_PATH` has priority over the
historical endpoint-relocation amendment. The revision admission may change only
the model revision and deployment while preserving provider alias, provider
type, request profile, and score semantics. It supplies both the admitted
threshold and runtime profile hash to shadow and synchronous runtime paths.

The historical relocation artifact remains immutable history and is still
required to fail closed when interpreted as authorization for the new model
revision.

The runtime validator consumes only the immutable dataset identity, semantic
digest, package count, and candidate count frozen in product code plus the
signed admission artifact. Raw HOLDOUT rows remain authoring and audit inputs;
they are deliberately excluded from the CX product image. Admission creation
still reloads and verifies the raw dataset, while startup validation does not.
This separation prevents an installed CX container from depending on
`scripts/smoke/data` and is covered by a regression test that fails if runtime
validation attempts to reload the sealed HOLDOUT source.

## Controlled Shadow Canary

A separate one-shot canary used four pre-existing public synthetic cases. It did
not read HOLDOUT data or mutate the primary retrieval decision.

- status: `PASS`
- provider calls: `4 / 4`
- maximum observed latency: `2672 ms`
- provider failures: `0`
- raw query/candidate persistence: prohibited
- runtime activation by canary: prohibited

## Verification

- focused answer-support and canonical binding regression: PASS
- CX Slice Gate: `3455 passed`
- CX statement / branch coverage: `99.17% / 98.16%`
- post-packaging corrective CX Slice Gate: PASS (`5 / 5` commands)
- runtime raw-HOLDOUT dependency regression: PASS
- static admission hash and target binding validation: PASS
- replay and tamper rejection: PASS
- provider failure terminal-receipt behavior: PASS
- canonical generation provider binding audit: PASS

## Operational Closure

The corrected exact-head operational sequence completed without replaying the
one-shot HOLDOUT or canary:

- exact implementation commit: `bd781ca057e0`
- canonical nine-image release set: `PASS`
- release-set digest:
  `sha256:a684c6f2481db99180db0783087e8d197fbd5787b125858cd8f4d06bd95e58a5`
- AE product-runtime image: `PASS`
- CX startup with the admitted Qwen3.8 answer-support revision: `PASS`
- resumed W80-CA00M.9 installed administration journey: `PASS`
- actual PostgreSQL / Playwright / screenshots: `true / true / 8`
- current domain worker restart and bootstrap evidence: `PASS`
- isolated database and Compose residue: `0`

The parent W80-CA00M.9B corrective boundary and its W80-CA00M.9 resume target
are therefore closed.
