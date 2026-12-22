BEGIN;

CREATE TABLE IF NOT EXISTS hr_approval_effect_receipt (
    effect_receipt_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL UNIQUE,
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    employee_ref TEXT NOT NULL,
    canonical_operation_id TEXT NOT NULL CHECK (
        canonical_operation_id IN (
            'HR.LEAVE.REQUEST',
            'HR.ATTENDANCE.ADJUST',
            'HR.DIRECT_ATTENDANCE.REQUEST',
            'HR.FLEXIBLE_SCHEDULE.REQUEST'
        )
    ),
    approval_case_ref TEXT NOT NULL,
    approval_revision INTEGER NOT NULL CHECK (approval_revision > 0),
    decision TEXT NOT NULL CHECK (decision = 'APPROVED'),
    approver_ref TEXT NOT NULL,
    decided_at TIMESTAMPTZ NOT NULL,
    authority_hash TEXT NOT NULL,
    effect_semantic_hash TEXT NOT NULL,
    materialized_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS hr_leave_balance_event (
    leave_event_id TEXT PRIMARY KEY,
    effect_receipt_id TEXT NOT NULL REFERENCES hr_approval_effect_receipt(effect_receipt_id),
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    employee_ref TEXT NOT NULL,
    leave_class TEXT NOT NULL,
    event_kind TEXT NOT NULL CHECK (
        event_kind IN ('CREDIT', 'RESERVE', 'USE', 'RELEASE', 'ADJUST')
    ),
    quantity_minutes INTEGER NOT NULL CHECK (quantity_minutes <> 0),
    effective_date DATE NOT NULL,
    prior_event_ref TEXT,
    semantic_hash TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_hr_leave_balance_projection
    ON hr_leave_balance_event (
        tenant_id, company_id, employee_ref, leave_class, effective_date
    );

CREATE TABLE IF NOT EXISTS hr_attendance_exception (
    exception_id TEXT PRIMARY KEY,
    effect_receipt_id TEXT NOT NULL REFERENCES hr_approval_effect_receipt(effect_receipt_id),
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    employee_ref TEXT NOT NULL,
    exception_kind TEXT NOT NULL CHECK (
        exception_kind IN (
            'DIRECT_TO_SITE', 'BUSINESS_TRIP', 'OFFSITE_WORK', 'REMOTE_WORK',
            'MISSING_IN', 'MISSING_OUT', 'DEVICE_FAILURE', 'ATTENDANCE_CORRECTION'
        )
    ),
    effective_from TIMESTAMPTZ NOT NULL,
    effective_until TIMESTAMPTZ NOT NULL,
    recognized_minutes INTEGER CHECK (
        recognized_minutes IS NULL OR recognized_minutes BETWEEN 0 AND 1440
    ),
    approval_proof_ref TEXT NOT NULL,
    semantic_hash TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL,
    CHECK (effective_until > effective_from)
);

CREATE INDEX IF NOT EXISTS ix_hr_attendance_exception_effective
    ON hr_attendance_exception (
        tenant_id, company_id, employee_ref, effective_from, effective_until
    );

CREATE TRIGGER trg_hr_approval_effect_receipt_immutable
BEFORE UPDATE OR DELETE ON hr_approval_effect_receipt
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

CREATE TRIGGER trg_hr_leave_balance_event_immutable
BEFORE UPDATE OR DELETE ON hr_leave_balance_event
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

CREATE TRIGGER trg_hr_attendance_exception_immutable
BEFORE UPDATE OR DELETE ON hr_attendance_exception
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2705_hr_leave_exception_effect',
    'Approved leave, attendance exception, and schedule effect authority'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
