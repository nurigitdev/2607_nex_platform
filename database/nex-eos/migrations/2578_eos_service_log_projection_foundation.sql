BEGIN;

CREATE TABLE IF NOT EXISTS service_log_entries (
    log_id TEXT PRIMARY KEY,
    service_log_schema_version TEXT NOT NULL DEFAULT 'service_log_entry.v1'
        CHECK (service_log_schema_version = 'service_log_entry.v1'),
    service_id TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL')),
    logger_name TEXT NOT NULL CHECK (char_length(logger_name) <= 160),
    message TEXT NOT NULL CHECK (char_length(message) <= 512),
    trace_id TEXT,
    request_id TEXT,
    job_id TEXT,
    subject_type TEXT,
    subject_id TEXT,
    attributes JSONB NOT NULL DEFAULT '{}'::jsonb,
    redacted_attribute_keys JSONB NOT NULL DEFAULT '[]'::jsonb,
    observed_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_service_log_entries_service_observed
    ON service_log_entries (service_id, observed_at DESC);
CREATE INDEX IF NOT EXISTS ix_service_log_entries_severity_observed
    ON service_log_entries (severity, observed_at DESC);
CREATE INDEX IF NOT EXISTS ix_service_log_entries_logger_observed
    ON service_log_entries (logger_name, observed_at DESC);
CREATE INDEX IF NOT EXISTS ix_service_log_entries_trace
    ON service_log_entries (trace_id);
CREATE INDEX IF NOT EXISTS ix_service_log_entries_request
    ON service_log_entries (request_id);
CREATE INDEX IF NOT EXISTS ix_service_log_entries_job
    ON service_log_entries (job_id);
CREATE INDEX IF NOT EXISTS ix_service_log_entries_subject
    ON service_log_entries (subject_type, subject_id);

CREATE TABLE IF NOT EXISTS service_log_retention_history (
    execution_id TEXT PRIMARY KEY,
    retention_history_schema_version TEXT NOT NULL DEFAULT 'service_log_retention_history_entry.v1'
        CHECK (retention_history_schema_version = 'service_log_retention_history_entry.v1'),
    service_id TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('DRY_RUN', 'EXECUTE')),
    execution_status TEXT NOT NULL CHECK (execution_status IN ('PLANNED', 'SUCCEEDED', 'BLOCKED', 'FAILED')),
    delete_enabled BOOLEAN NOT NULL DEFAULT false,
    retention_days INTEGER NOT NULL CHECK (retention_days >= 7 AND retention_days <= 365),
    retention_cutoff TIMESTAMPTZ NOT NULL,
    checked_at TIMESTAMPTZ NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL,
    candidate_count INTEGER NOT NULL CHECK (candidate_count >= 0),
    deleted_count INTEGER NOT NULL CHECK (deleted_count >= 0),
    requested_by JSONB NOT NULL DEFAULT '{}'::jsonb,
    idempotency_key TEXT,
    trace_id TEXT,
    request_id TEXT,
    blocked_reason TEXT,
    error JSONB,
    execution JSONB NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_service_log_retention_history_service_recorded
    ON service_log_retention_history (service_id, recorded_at DESC);
CREATE INDEX IF NOT EXISTS ix_service_log_retention_history_status_recorded
    ON service_log_retention_history (execution_status, recorded_at DESC);
CREATE INDEX IF NOT EXISTS ix_service_log_retention_history_mode_recorded
    ON service_log_retention_history (mode, recorded_at DESC);
CREATE INDEX IF NOT EXISTS ix_service_log_retention_history_trace
    ON service_log_retention_history (trace_id);
CREATE INDEX IF NOT EXISTS ix_service_log_retention_history_request
    ON service_log_retention_history (request_id);
CREATE INDEX IF NOT EXISTS ix_service_log_retention_history_idempotency
    ON service_log_retention_history (idempotency_key);

INSERT INTO schema_migrations (version, description)
VALUES ('2578_eos_service_log_projection_foundation', 'EOS owner service log projection foundation')
ON CONFLICT (version) DO NOTHING;

COMMIT;
