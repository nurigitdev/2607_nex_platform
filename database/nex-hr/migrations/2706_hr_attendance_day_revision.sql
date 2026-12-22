BEGIN;

CREATE TABLE IF NOT EXISTS hr_attendance_day_revision (
    day_revision_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    employee_ref TEXT NOT NULL,
    business_date DATE NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    supersedes_revision_id TEXT,
    calendar_release_id TEXT NOT NULL,
    schedule_assignment_id TEXT NOT NULL,
    schedule_policy_id TEXT NOT NULL,
    workforce_authority_hash TEXT NOT NULL,
    evidence_set_hash TEXT NOT NULL,
    presence_class TEXT NOT NULL CHECK (
        presence_class IN ('ONSITE', 'APPROVED_OFFSITE', 'NO_EVIDENCE', 'INCOMPLETE_EVIDENCE')
    ),
    schedule_class TEXT NOT NULL CHECK (
        schedule_class IN ('ON_TIME', 'LATE_CANDIDATE', 'EARLY_LEAVE_CANDIDATE', 'NOT_APPLICABLE')
    ),
    pay_class TEXT NOT NULL CHECK (
        pay_class IN ('PAID_WORK', 'PAID_LEAVE', 'UNPAID', 'UNRESOLVED')
    ),
    capacity_class TEXT NOT NULL CHECK (
        capacity_class IN ('PROJECT_CLAIMABLE', 'NON_PROJECT_PAID', 'UNAVAILABLE', 'OVERTIME_SEPARATE', 'UNRESOLVED')
    ),
    review_state TEXT NOT NULL CHECK (
        review_state IN ('AUTOMATIC', 'EMPLOYEE_CONFIRMED', 'MANAGER_REVIEWED', 'HR_CONFIRMED', 'UNRESOLVED')
    ),
    required_minutes INTEGER NOT NULL CHECK (required_minutes BETWEEN 0 AND 1440),
    recognized_minutes INTEGER NOT NULL CHECK (recognized_minutes BETWEEN 0 AND 1440),
    paid_leave_minutes INTEGER NOT NULL CHECK (paid_leave_minutes BETWEEN 0 AND 1440),
    unpaid_minutes INTEGER NOT NULL CHECK (unpaid_minutes BETWEEN 0 AND 1440),
    project_claimable_minutes INTEGER NOT NULL CHECK (project_claimable_minutes BETWEEN 0 AND 1440),
    non_project_paid_minutes INTEGER NOT NULL CHECK (non_project_paid_minutes BETWEEN 0 AND 1440),
    unresolved_codes JSONB NOT NULL DEFAULT '[]'::jsonb,
    reconciled_at TIMESTAMPTZ NOT NULL,
    semantic_hash TEXT NOT NULL,
    UNIQUE (tenant_id, company_id, employee_ref, business_date, revision),
    UNIQUE (tenant_id, company_id, employee_ref, business_date, evidence_set_hash)
);

CREATE INDEX IF NOT EXISTS ix_hr_attendance_day_current
    ON hr_attendance_day_revision (
        tenant_id, company_id, employee_ref, business_date, revision DESC
    );

CREATE TRIGGER trg_hr_attendance_day_revision_immutable
BEFORE UPDATE OR DELETE ON hr_attendance_day_revision
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2706_hr_attendance_day_revision',
    'Deterministic multidimensional attendance day revisions'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
