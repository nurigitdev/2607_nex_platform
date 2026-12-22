BEGIN;

CREATE TABLE IF NOT EXISTS hr_attendance_period_close (
    close_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL UNIQUE,
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    supersedes_close_id TEXT,
    close_state TEXT NOT NULL CHECK (close_state IN ('CLOSED', 'REOPENED')),
    roster_hash TEXT NOT NULL,
    daily_revision_set_hash TEXT NOT NULL,
    policy_hash TEXT NOT NULL,
    authority_hash TEXT NOT NULL,
    employee_count INTEGER NOT NULL CHECK (employee_count >= 0),
    unresolved_count INTEGER NOT NULL CHECK (unresolved_count >= 0),
    scheduled_regular_minutes BIGINT NOT NULL CHECK (scheduled_regular_minutes >= 0),
    recognized_regular_work_minutes BIGINT NOT NULL CHECK (recognized_regular_work_minutes >= 0),
    project_claimable_minutes BIGINT NOT NULL CHECK (project_claimable_minutes >= 0),
    paid_non_project_minutes BIGINT NOT NULL CHECK (paid_non_project_minutes >= 0),
    paid_leave_minutes BIGINT NOT NULL CHECK (paid_leave_minutes >= 0),
    unpaid_absence_minutes BIGINT NOT NULL CHECK (unpaid_absence_minutes >= 0),
    approved_overtime_minutes BIGINT NOT NULL CHECK (approved_overtime_minutes >= 0),
    unresolved_minutes BIGINT NOT NULL CHECK (unresolved_minutes >= 0),
    decided_by TEXT NOT NULL,
    decision_reason TEXT,
    recorded_at TIMESTAMPTZ NOT NULL,
    semantic_hash TEXT NOT NULL,
    CHECK (period_end >= period_start),
    UNIQUE (tenant_id, company_id, period_start, period_end, revision)
);

CREATE INDEX IF NOT EXISTS ix_hr_attendance_period_close_current
    ON hr_attendance_period_close (
        tenant_id, company_id, period_start, period_end, revision DESC
    );

CREATE TABLE IF NOT EXISTS hr_monthly_attendance_capacity_snapshot (
    snapshot_id TEXT PRIMARY KEY,
    close_id TEXT NOT NULL REFERENCES hr_attendance_period_close(close_id),
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    employee_ref TEXT NOT NULL,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    close_revision INTEGER NOT NULL CHECK (close_revision > 0),
    scheduled_regular_minutes INTEGER NOT NULL CHECK (scheduled_regular_minutes >= 0),
    recognized_regular_work_minutes INTEGER NOT NULL CHECK (recognized_regular_work_minutes >= 0),
    project_claimable_minutes INTEGER NOT NULL CHECK (project_claimable_minutes >= 0),
    paid_non_project_minutes INTEGER NOT NULL CHECK (paid_non_project_minutes >= 0),
    paid_leave_minutes INTEGER NOT NULL CHECK (paid_leave_minutes >= 0),
    unpaid_absence_minutes INTEGER NOT NULL CHECK (unpaid_absence_minutes >= 0),
    approved_overtime_minutes INTEGER NOT NULL CHECK (approved_overtime_minutes >= 0),
    unresolved_minutes INTEGER NOT NULL CHECK (unresolved_minutes >= 0),
    day_revision_set_hash TEXT NOT NULL,
    completeness_state TEXT NOT NULL CHECK (completeness_state = 'COMPLETE'),
    semantic_hash TEXT NOT NULL,
    UNIQUE (close_id, employee_ref)
);

CREATE INDEX IF NOT EXISTS ix_hr_monthly_capacity_employee_period
    ON hr_monthly_attendance_capacity_snapshot (
        tenant_id, company_id, employee_ref, period_start, period_end,
        close_revision DESC
    );

CREATE TRIGGER trg_hr_attendance_period_close_immutable
BEFORE UPDATE OR DELETE ON hr_attendance_period_close
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

CREATE TRIGGER trg_hr_monthly_capacity_snapshot_immutable
BEFORE UPDATE OR DELETE ON hr_monthly_attendance_capacity_snapshot
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2707_hr_attendance_period_close',
    'Immutable attendance period close revisions and monthly capacity snapshots'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
