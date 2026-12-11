# Limited READ Primary host

R15-S02 implementation and isolated qualification only. This artifact has no
production admission; the actual production tenant and protected settings
remain unconfirmed. R15-S02 remains incomplete.

- Rust 1.99.1 / Edition 2024; unchanged Core8352c9e and 55 reviewed registry packages.
- Whole-package Ed25519 verification, exact package-file/package/semantic hashes,
  and selection of only `MYBEE.D12.PROJECT_WORK_CODE_CONTEXT@1.0.0`.
- Only `PROJECT.WORK_CODE_SET.GET@1.0.0` and its fixed contract hash are exposed.
  The co-packaged D04 WRITE Skill is unavailable. No WRITE/approval/reservation
  provider exists in this host boundary.
- An authenticated per-Job owner-start RPC must persist ASSIGNED→RUNNING before
  Runtime is entered. Duplicate processes cannot start the same owner twice.
- The AE-owned Result transaction persists the Result and terminal owner state
  atomically. Stored delivery after ACK loss never executes Runtime or a provider.
- Realm is `rehearsal`; production is refused by the admission and native profile.
  Synthetic tenant/clock and isolated PostgreSQL tests are not production evidence.
- The approved 30-minute / 10-new-job / concurrency-1 bounds apply to new
  assignments. Rollback preserves existing owners and stored Results.

Existing dev/test/READ-shadow artifacts, Oracle28a949e, parity lock, ordinary
Python planning/Worker routes and all previous admission entries are preserved.
Native coverage includes every `src/*.rs` file, with executable-owned profiles,
no exclusions or warning waiver, and the existing Platform-host 95%/94% policy.
Frozen Core's 99%/98% coverage is reported separately.
