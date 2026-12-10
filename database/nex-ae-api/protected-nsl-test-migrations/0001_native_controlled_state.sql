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
