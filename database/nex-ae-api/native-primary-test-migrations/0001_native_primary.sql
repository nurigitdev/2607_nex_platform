CREATE TABLE IF NOT EXISTS ae_native_nsl_checkpoint (
    tenant_id TEXT NOT NULL CHECK (char_length(tenant_id) BETWEEN 1 AND 128),
    execution_id TEXT NOT NULL CHECK (char_length(execution_id) BETWEEN 1 AND 256),
    checkpoint_version BIGINT NOT NULL CHECK (checkpoint_version > 0),
    business_operation_id TEXT NOT NULL,
    body BYTEA NOT NULL CHECK (octet_length(body) BETWEEN 1 AND 8388608),
    body_sha256 TEXT NOT NULL CHECK (body_sha256 ~ '^[0-9a-f]{64}$'),
    claim_id TEXT,
    consumed BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (tenant_id, execution_id, checkpoint_version)
);
CREATE TABLE IF NOT EXISTS ae_native_nsl_outcome (
    tenant_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    invocation_id TEXT NOT NULL,
    requested_record_hash TEXT NOT NULL,
    record_hash TEXT NOT NULL CHECK (record_hash ~ '^sha256:[0-9a-f]{64}$'),
    body BYTEA NOT NULL CHECK (octet_length(body) BETWEEN 1 AND 8388608),
    body_sha256 TEXT NOT NULL CHECK (body_sha256 ~ '^[0-9a-f]{64}$'),
    persisted_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (tenant_id, execution_id, invocation_id),
    UNIQUE (tenant_id, record_hash),
    FOREIGN KEY (tenant_id, execution_id, invocation_id)
      REFERENCES ae_nsl_write_evidence (tenant_id, nsl_execution_id, invocation_id)
);
CREATE TABLE IF NOT EXISTS ae_native_nsl_test_schema (
    version TEXT PRIMARY KEY,
    sql_sha256 TEXT NOT NULL CHECK (sql_sha256 ~ '^[0-9a-f]{64}$'),
    installed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- R15-S01 native profile records; ordinary migration inventory unchanged.
CREATE TABLE ae_native_primary_schema (
    version TEXT PRIMARY KEY,
    sql_sha256 TEXT NOT NULL,
    installed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE ae_native_primary_binding (
    tenant_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    agent_execution_id TEXT NOT NULL,
    executable_plan_id UUID NOT NULL,
    executable_step_id TEXT NOT NULL,
    business_operation_id TEXT NOT NULL,
    backend_profile TEXT NOT NULL CHECK (backend_profile = 'DEV_TEST_RUST_PRIMARY'),
    binding_hash TEXT NOT NULL,
    body BYTEA NOT NULL,
    PRIMARY KEY (tenant_id,execution_id),
    UNIQUE (tenant_id,executable_step_id),
    FOREIGN KEY (tenant_id,executable_step_id) REFERENCES ae_executable_step(tenant_id,executable_step_id)
);
CREATE TABLE ae_native_primary_progress (
    tenant_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    sequence INTEGER NOT NULL CHECK (sequence BETWEEN 1 AND 4),
    state TEXT NOT NULL CHECK (state IN ('STARTED','SKILL_RESOLVED','RUNNING','COMPLETED','FAILED')),
    event_hash TEXT NOT NULL,
    body BYTEA NOT NULL,
    PRIMARY KEY (tenant_id,execution_id,sequence),
    FOREIGN KEY (tenant_id,execution_id) REFERENCES ae_native_primary_binding(tenant_id,execution_id)
);
CREATE TABLE ae_native_primary_run (
    tenant_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    phase TEXT NOT NULL CHECK (phase IN ('READ','SUSPEND','RESUME')),
    runtime_status TEXT NOT NULL,
    worker_state TEXT NOT NULL CHECK (worker_state IN ('WAITING','SUCCEEDED','FAILED','BLOCKED','CANCELLED','RECONCILIATION_REQUIRED')),
    result_hash TEXT NOT NULL,
    body BYTEA NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id,execution_id,phase),
    FOREIGN KEY (tenant_id,execution_id) REFERENCES ae_native_primary_binding(tenant_id,execution_id)
);
CREATE TABLE ae_native_primary_snapshot (
    tenant_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    value_hash TEXT NOT NULL,
    body BYTEA NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id,execution_id),
    FOREIGN KEY (tenant_id,execution_id) REFERENCES ae_native_primary_binding(tenant_id,execution_id)
);
CREATE TABLE ae_native_primary_attempt (
    tenant_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    phase TEXT NOT NULL CHECK (phase IN ('READ','SUSPEND','RESUME')),
    runtime_job_id TEXT NOT NULL,
    lease_token TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (tenant_id,execution_id,phase),
    FOREIGN KEY (tenant_id,execution_id) REFERENCES ae_native_primary_binding(tenant_id,execution_id)
);

CREATE TABLE ae_native_primary_replay_snapshot (
    tenant_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    record_hash TEXT NOT NULL CHECK(record_hash ~ '^[0-9a-f]{64}$'),
    body BYTEA NOT NULL CHECK(octet_length(body) BETWEEN 1 AND 8388608),
    PRIMARY KEY(tenant_id,execution_id,snapshot_id),
    FOREIGN KEY(tenant_id,execution_id) REFERENCES ae_native_primary_binding(tenant_id,execution_id)
);

CREATE TABLE ae_native_primary_comparison (
    tenant_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    phase TEXT NOT NULL CHECK(phase IN ('READ','SUSPEND','RESUME')),
    report_hash TEXT NOT NULL,
    body BYTEA NOT NULL,
    PRIMARY KEY(tenant_id,execution_id,phase),
    FOREIGN KEY(tenant_id,execution_id) REFERENCES ae_native_primary_binding(tenant_id,execution_id)
);

CREATE TABLE ae_native_primary_delivery (
    tenant_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    phase TEXT NOT NULL CHECK(phase IN ('READ','SUSPEND','RESUME')),
    result_hash TEXT NOT NULL,
    body BYTEA NOT NULL,
    PRIMARY KEY(tenant_id,execution_id,phase),
    FOREIGN KEY(tenant_id,execution_id) REFERENCES ae_native_primary_binding(tenant_id,execution_id)
);
CREATE TABLE ae_native_primary_delivery_fault (
    tenant_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    phase TEXT NOT NULL CHECK(phase IN ('READ','SUSPEND','RESUME')),
    result_hash TEXT NOT NULL,
    body BYTEA NOT NULL,
    PRIMARY KEY(tenant_id,execution_id,phase),
    FOREIGN KEY(tenant_id,execution_id) REFERENCES ae_native_primary_binding(tenant_id,execution_id)
);
