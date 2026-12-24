BEGIN;
ALTER TABLE hr_approval_effect_receipt
    ADD COLUMN leave_class TEXT,
    ADD COLUMN entitlement_period_start DATE,
    ADD COLUMN entitlement_period_end DATE,
    ADD COLUMN entitlement_source_reference TEXT,
    ADD COLUMN entitlement_source_revision INTEGER;
ALTER TABLE hr_approval_effect_receipt
    DROP CONSTRAINT hr_approval_effect_receipt_canonical_operation_id_check;
ALTER TABLE hr_approval_effect_receipt ADD CONSTRAINT ck_hr_effect_operation CHECK (
    canonical_operation_id IN ('HR.LEAVE.REQUEST','HR.ATTENDANCE.ADJUST',
        'HR.DIRECT_ATTENDANCE.REQUEST','HR.FLEXIBLE_SCHEDULE.REQUEST',
        'HR.LEAVE_ENTITLEMENT.ISSUE','HR.LEAVE_ENTITLEMENT.ADJUST')
);
ALTER TABLE hr_approval_effect_receipt DROP CONSTRAINT ck_hr_effect_source_shape;
ALTER TABLE hr_approval_effect_receipt ADD CONSTRAINT ck_hr_effect_source_shape CHECK (
    (source_schema_version='legacy.v1'
        AND canonical_operation_id NOT IN ('HR.LEAVE_ENTITLEMENT.ISSUE','HR.LEAVE_ENTITLEMENT.ADJUST'))
    OR (source_schema_version='eos.hr-approved-effect.v2'
        AND canonical_operation_id NOT IN ('HR.LEAVE_ENTITLEMENT.ISSUE','HR.LEAVE_ENTITLEMENT.ADJUST')
        AND effect_id IS NOT NULL AND event_id IS NOT NULL
        AND event_payload_hash IS NOT NULL AND authority_receipt_json IS NOT NULL
        AND jsonb_typeof(authority_receipt_json)='object')
    OR (source_schema_version='hr.leave-entitlement-authority.v1'
        AND canonical_operation_id IN ('HR.LEAVE_ENTITLEMENT.ISSUE','HR.LEAVE_ENTITLEMENT.ADJUST')
        AND effect_id IS NOT NULL AND event_id IS NULL AND event_payload_hash IS NULL
        AND authority_receipt_json IS NOT NULL
        AND jsonb_typeof(authority_receipt_json)='object'
        AND COALESCE(authority_receipt_json->>'issuer_service'='nex-hr',false)
        AND COALESCE(authority_receipt_json->>'schema_version'=source_schema_version,false)
        AND COALESCE(authority_receipt_json->>'tenant_id'=tenant_id,false)
        AND leave_class IS NOT NULL
        AND entitlement_period_start IS NOT NULL AND entitlement_period_end IS NOT NULL
        AND entitlement_period_end BETWEEN entitlement_period_start AND entitlement_period_start + 365
        AND entitlement_source_reference IS NOT NULL
        AND entitlement_source_revision IS NOT NULL
        AND entitlement_source_revision > 0)
);
CREATE UNIQUE INDEX ux_hr_entitlement_source ON hr_approval_effect_receipt
    (tenant_id,company_id,employee_ref,leave_class,entitlement_period_start,
     entitlement_period_end,entitlement_source_reference,entitlement_source_revision)
    WHERE source_schema_version='hr.leave-entitlement-authority.v1';
CREATE UNIQUE INDEX ux_hr_entitlement_opening ON hr_approval_effect_receipt
    (tenant_id,company_id,employee_ref,leave_class,entitlement_period_start,entitlement_period_end)
    WHERE canonical_operation_id='HR.LEAVE_ENTITLEMENT.ISSUE';
INSERT INTO schema_migrations(version,description) VALUES
    ('2709_hr_leave_entitlement_authority','Manual HR entitlement decisions and period-bound proven ledger');
COMMIT;
