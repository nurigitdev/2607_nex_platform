BEGIN;

CREATE TABLE IF NOT EXISTS hr_work_calendar_release (
    release_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL UNIQUE,
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    timezone_name TEXT NOT NULL,
    calendar_year INTEGER NOT NULL CHECK (calendar_year BETWEEN 2000 AND 2200),
    revision INTEGER NOT NULL CHECK (revision > 0),
    effective_from DATE NOT NULL,
    effective_until DATE NOT NULL,
    approval_proof_ref TEXT NOT NULL,
    policy_hash TEXT NOT NULL,
    semantic_hash TEXT NOT NULL,
    released_at TIMESTAMPTZ NOT NULL,
    UNIQUE (tenant_id, company_id, calendar_year, revision),
    CHECK (effective_until >= effective_from)
);

CREATE INDEX IF NOT EXISTS ix_hr_calendar_effective
    ON hr_work_calendar_release (
        tenant_id, company_id, calendar_year, revision DESC
    );

CREATE TABLE IF NOT EXISTS hr_work_calendar_day (
    release_id TEXT NOT NULL REFERENCES hr_work_calendar_release(release_id),
    calendar_date DATE NOT NULL,
    day_kind TEXT NOT NULL CHECK (
        day_kind IN ('WORKDAY', 'WEEKEND', 'PUBLIC_HOLIDAY', 'COMPANY_HOLIDAY')
    ),
    required_minutes INTEGER NOT NULL CHECK (
        required_minutes BETWEEN 0 AND 1440
    ),
    label TEXT,
    semantic_hash TEXT NOT NULL,
    PRIMARY KEY (release_id, calendar_date)
);

CREATE TABLE IF NOT EXISTS hr_work_schedule_policy (
    policy_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL UNIQUE,
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    policy_code TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    schedule_kind TEXT NOT NULL CHECK (
        schedule_kind IN ('STANDARD', 'FLEXIBLE', 'SHIFT')
    ),
    timezone_name TEXT NOT NULL,
    required_minutes INTEGER NOT NULL CHECK (
        required_minutes BETWEEN 1 AND 1440
    ),
    start_minute INTEGER NOT NULL CHECK (start_minute BETWEEN 0 AND 1439),
    end_minute INTEGER NOT NULL CHECK (end_minute BETWEEN 0 AND 1439),
    core_start_minute INTEGER CHECK (
        core_start_minute IS NULL OR core_start_minute BETWEEN 0 AND 1439
    ),
    core_end_minute INTEGER CHECK (
        core_end_minute IS NULL OR core_end_minute BETWEEN 0 AND 1439
    ),
    break_minutes INTEGER NOT NULL CHECK (break_minutes BETWEEN 0 AND 720),
    overnight_rule TEXT NOT NULL CHECK (
        overnight_rule IN ('START_DATE', 'END_DATE')
    ),
    effective_from DATE NOT NULL,
    effective_until DATE,
    approval_proof_ref TEXT NOT NULL,
    semantic_hash TEXT NOT NULL,
    released_at TIMESTAMPTZ NOT NULL,
    UNIQUE (tenant_id, company_id, policy_code, revision),
    CHECK (effective_until IS NULL OR effective_until >= effective_from),
    CHECK (
        (core_start_minute IS NULL AND core_end_minute IS NULL)
        OR (core_start_minute IS NOT NULL AND core_end_minute IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS ix_hr_schedule_policy_effective
    ON hr_work_schedule_policy (
        tenant_id, company_id, policy_code, effective_from, revision DESC
    );

CREATE TABLE IF NOT EXISTS hr_employee_schedule_assignment (
    assignment_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL UNIQUE,
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    employee_ref TEXT NOT NULL,
    policy_id TEXT NOT NULL REFERENCES hr_work_schedule_policy(policy_id),
    effective_from DATE NOT NULL,
    effective_until DATE,
    source_approval_ref TEXT NOT NULL,
    semantic_hash TEXT NOT NULL,
    assigned_at TIMESTAMPTZ NOT NULL,
    CHECK (effective_until IS NULL OR effective_until >= effective_from)
);

CREATE INDEX IF NOT EXISTS ix_hr_schedule_assignment_effective
    ON hr_employee_schedule_assignment (
        tenant_id, company_id, employee_ref, effective_from
    );

CREATE OR REPLACE FUNCTION hr_reject_schedule_assignment_overlap()
RETURNS TRIGGER AS $$
BEGIN
    IF EXISTS (
        SELECT 1
          FROM hr_employee_schedule_assignment existing
         WHERE existing.tenant_id = NEW.tenant_id
           AND existing.company_id = NEW.company_id
           AND existing.employee_ref = NEW.employee_ref
           AND (existing.effective_until IS NULL
                OR existing.effective_until >= NEW.effective_from)
           AND (NEW.effective_until IS NULL
                OR existing.effective_from <= NEW.effective_until)
    ) THEN
        RAISE EXCEPTION 'overlapping EmployeeScheduleAssignment';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_hr_schedule_assignment_overlap
    ON hr_employee_schedule_assignment;
CREATE TRIGGER trg_hr_schedule_assignment_overlap
BEFORE INSERT ON hr_employee_schedule_assignment
FOR EACH ROW EXECUTE FUNCTION hr_reject_schedule_assignment_overlap();

CREATE OR REPLACE FUNCTION hr_reject_immutable_record_change()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'NeX-HR released records are append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_hr_calendar_release_immutable
BEFORE UPDATE OR DELETE ON hr_work_calendar_release
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

CREATE TRIGGER trg_hr_calendar_day_immutable
BEFORE UPDATE OR DELETE ON hr_work_calendar_day
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

CREATE TRIGGER trg_hr_schedule_policy_immutable
BEFORE UPDATE OR DELETE ON hr_work_schedule_policy
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

CREATE TRIGGER trg_hr_schedule_assignment_immutable
BEFORE UPDATE OR DELETE ON hr_employee_schedule_assignment
FOR EACH ROW EXECUTE FUNCTION hr_reject_immutable_record_change();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2703_hr_work_calendar_schedule',
    'Effective work calendar and schedule authorities'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
