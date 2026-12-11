CREATE TABLE ae_nsl_limited_rollout (
    realm TEXT NOT NULL CHECK(realm IN ('production','rehearsal')),
    rollout_id TEXT NOT NULL,
    revision BIGINT NOT NULL CHECK(revision > 0),
    state TEXT NOT NULL CHECK(state IN ('DISABLED','ACTIVE','ROLLED_BACK')),
    descriptor_hash TEXT NOT NULL,
    body BYTEA NOT NULL,
    admitted_jobs BIGINT NOT NULL DEFAULT 0 CHECK(admitted_jobs >= 0),
    event_sequence BIGINT NOT NULL DEFAULT 0,
    last_event_hash TEXT,
    PRIMARY KEY(realm,rollout_id)
);
CREATE TABLE ae_nsl_limited_owner (
    realm TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    business_operation_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    rollout_id TEXT NOT NULL,
    rollout_revision BIGINT NOT NULL,
    backend TEXT NOT NULL CHECK(backend IN ('RUST','PYTHON')),
    request_hash TEXT NOT NULL,
    owner_hash TEXT NOT NULL,
    body BYTEA NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('ASSIGNED','RUNNING','WAITING','RECONCILIATION_REQUIRED','COMPLETED','FAILED','CANCELLED')),
    version BIGINT NOT NULL CHECK(version > 0),
    state_body BYTEA NOT NULL,
    PRIMARY KEY(realm,tenant_id,business_operation_id),
    UNIQUE(realm,tenant_id,execution_id),
    FOREIGN KEY(realm,rollout_id) REFERENCES ae_nsl_limited_rollout(realm,rollout_id)
);
CREATE INDEX ae_nsl_limited_inflight ON ae_nsl_limited_owner(realm,rollout_id,backend,state);
CREATE TABLE ae_nsl_limited_event (
    realm TEXT NOT NULL,
    rollout_id TEXT NOT NULL,
    sequence BIGINT NOT NULL,
    kind TEXT NOT NULL,
    record_hash TEXT NOT NULL,
    previous_hash TEXT,
    body BYTEA NOT NULL,
    PRIMARY KEY(realm,rollout_id,sequence),
    FOREIGN KEY(realm,rollout_id) REFERENCES ae_nsl_limited_rollout(realm,rollout_id)
);
