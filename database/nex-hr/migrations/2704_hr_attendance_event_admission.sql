BEGIN;

CREATE TABLE IF NOT EXISTS hr_attendance_source (
    source_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL UNIQUE,
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    source_system TEXT NOT NULL,
    caller_service_id TEXT NOT NULL,
    site_ref TEXT,
    timezone_name TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'INACTIVE')),
    authority_ref TEXT NOT NULL,
    semantic_hash TEXT NOT NULL,
    registered_at TIMESTAMPTZ NOT NULL,
    UNIQUE (tenant_id, company_id, source_system)
);

CREATE TABLE IF NOT EXISTS hr_attendance_identity_mapping (
    mapping_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL UNIQUE,
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES hr_attendance_source(source_id),
    external_subject_ref TEXT NOT NULL,
    employee_ref TEXT NOT NULL,
    effective_from TIMESTAMPTZ NOT NULL,
    effective_until TIMESTAMPTZ,
    authority_ref TEXT NOT NULL,
    semantic_hash TEXT NOT NULL,
    mapped_at TIMESTAMPTZ NOT NULL,
    UNIQUE (source_id, external_subject_ref, effective_from),
    CHECK (effective_until IS NULL OR effective_until > effective_from)
);

CREATE INDEX IF NOT EXISTS ix_hr_attendance_identity_effective
    ON hr_attendance_identity_mapping (
        tenant_id, company_id, source_id, external_subject_ref, effective_from
    );

CREATE TABLE IF NOT EXISTS hr_attendance_event (
    event_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES hr_attendance_source(source_id),
    source_event_id TEXT NOT NULL,
    employee_ref TEXT NOT NULL,
    event_type TEXT NOT NULL CHECK (event_type IN ('ACCESS_IN', 'ACCESS_OUT')),
    site_ref TEXT,
    occurred_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL,
    source_digest TEXT NOT NULL,
    semantic_hash TEXT NOT NULL,
    is_late BOOLEAN NOT NULL,
    is_out_of_order BOOLEAN NOT NULL,
    UNIQUE (tenant_id, source_id, source_event_id)
);

CREATE INDEX IF NOT EXISTS ix_hr_attendance_event_employee_time
    ON hr_attendance_event (
        tenant_id, company_id, employee_ref, occurred_at, event_id
    );

CREATE TABLE IF NOT EXISTS hr_attendance_event_quarantine (
    quarantine_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    company_id TEXT,
    source_id TEXT,
    source_event_id TEXT,
    reason_code TEXT NOT NULL,
    payload_digest TEXT NOT NULL,
    existing_event_id TEXT,
    observed_at TIMESTAMPTZ NOT NULL,
    caller_service_id TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_hr_attendance_quarantine_source_time
    ON hr_attendance_event_quarantine (
        tenant_id, source_id, observed_at DESC
    );

CREATE TRIGGER trg_hr_attendance_source_immutable
BEFORE UPDATE OR DELETE ON hr_attendance_source
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

CREATE TRIGGER trg_hr_attendance_identity_immutable
BEFORE UPDATE OR DELETE ON hr_attendance_identity_mapping
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

CREATE TRIGGER trg_hr_attendance_event_immutable
BEFORE UPDATE OR DELETE ON hr_attendance_event
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

CREATE TRIGGER trg_hr_attendance_quarantine_immutable
BEFORE UPDATE OR DELETE ON hr_attendance_event_quarantine
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2704_hr_attendance_event_admission',
    'Immutable attendance source, identity mapping, event, and quarantine authority'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
