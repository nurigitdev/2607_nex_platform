BEGIN;

-- Existing day revisions remain immutable; NULL denotes a pre-binding revision.
ALTER TABLE hr_attendance_day_revision
    ADD COLUMN IF NOT EXISTS leave_effect_set_hash TEXT;

CREATE INDEX IF NOT EXISTS ix_hr_cancellation_scope_period
    ON hr_approval_effect_receipt
    (tenant_id, company_id, employee_ref, entitlement_period_start, entitlement_period_end)
    WHERE source_schema_version = 'eos.hr-leave-cancellation.v1';
CREATE INDEX IF NOT EXISTS ix_hr_leave_event_receipt
    ON hr_leave_balance_event (effect_receipt_id);

INSERT INTO schema_migrations (version, description)
VALUES ('2711_hr_leave_cancellation_day_binding',
        'Cancellation lineage binding for immutable attendance day revisions')
ON CONFLICT (version) DO NOTHING;

COMMIT;
