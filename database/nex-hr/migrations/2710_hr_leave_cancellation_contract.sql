BEGIN;

ALTER TABLE hr_approval_effect_receipt DROP CONSTRAINT ck_hr_effect_operation;
ALTER TABLE hr_approval_effect_receipt ADD CONSTRAINT ck_hr_effect_operation CHECK (
    canonical_operation_id IN ('HR.LEAVE.REQUEST','HR.ATTENDANCE.ADJUST',
        'HR.DIRECT_ATTENDANCE.REQUEST','HR.FLEXIBLE_SCHEDULE.REQUEST',
        'HR.LEAVE_ENTITLEMENT.ISSUE','HR.LEAVE_ENTITLEMENT.ADJUST','HR.LEAVE.CANCEL')
);
ALTER TABLE hr_approval_effect_receipt DROP CONSTRAINT ck_hr_effect_source_shape;
ALTER TABLE hr_approval_effect_receipt ADD CONSTRAINT ck_hr_effect_source_shape CHECK (
    (source_schema_version='legacy.v1'
        AND canonical_operation_id NOT IN ('HR.LEAVE_ENTITLEMENT.ISSUE','HR.LEAVE_ENTITLEMENT.ADJUST','HR.LEAVE.CANCEL'))
    OR (source_schema_version='eos.hr-approved-effect.v2'
        AND canonical_operation_id NOT IN ('HR.LEAVE_ENTITLEMENT.ISSUE','HR.LEAVE_ENTITLEMENT.ADJUST','HR.LEAVE.CANCEL')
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
    OR (source_schema_version='eos.hr-leave-cancellation.v1'
        AND canonical_operation_id='HR.LEAVE.CANCEL'
        AND effect_id IS NOT NULL AND event_id IS NOT NULL
        AND event_payload_hash IS NOT NULL AND authority_receipt_json IS NOT NULL
        AND jsonb_typeof(authority_receipt_json)='object'
        AND operation_id=effect_id AND authority_hash=effect_semantic_hash
        AND leave_class IS NOT NULL
        AND entitlement_period_start IS NOT NULL AND entitlement_period_end IS NOT NULL
        AND entitlement_period_end BETWEEN entitlement_period_start AND entitlement_period_start + 365
        AND COALESCE(
            authority_receipt_json->>'schema_version'=source_schema_version
            AND authority_receipt_json->>'canonical_operation_id'=canonical_operation_id
            AND authority_receipt_json->>'handler_key'='nex_hr.leave_cancellation.v1'
            AND authority_receipt_json->>'tenant_id'=tenant_id
            AND authority_receipt_json->>'company_id'=company_id
            AND authority_receipt_json->>'employee_ref'=employee_ref
            AND authority_receipt_json->>'effect_id'=effect_id
            AND authority_receipt_json->>'effect_semantic_hash'=effect_semantic_hash
            AND authority_receipt_json->>'case_id'=approval_case_ref
            AND authority_receipt_json->>'document_revision'=approval_revision::text
            AND authority_receipt_json->>'leave_class'=leave_class
            AND authority_receipt_json->>'entitlement_period_start'=entitlement_period_start::text
            AND authority_receipt_json->>'entitlement_period_end'=entitlement_period_end::text
            AND CASE WHEN jsonb_typeof(authority_receipt_json->'targets')='array'
                THEN jsonb_array_length(authority_receipt_json->'targets') BETWEEN 1 AND 366
                ELSE false END,
            false))
);

ALTER TABLE hr_leave_balance_event DROP CONSTRAINT hr_leave_balance_event_event_kind_check;
ALTER TABLE hr_leave_balance_event ADD CONSTRAINT ck_hr_leave_event_kind CHECK (
    event_kind IN ('CREDIT','RESERVE','USE','RELEASE','ADJUST','USE_REVERSAL')
);

CREATE FUNCTION hr_validate_cancellation_ledger_entry()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    receipt hr_approval_effect_receipt%ROWTYPE;
    original hr_leave_balance_event%ROWTYPE;
    target JSONB;
    matches INTEGER;
    original_kind TEXT;
BEGIN
    SELECT * INTO receipt FROM hr_approval_effect_receipt
        WHERE effect_receipt_id=NEW.effect_receipt_id;
    IF receipt.canonical_operation_id IS DISTINCT FROM 'HR.LEAVE.CANCEL' THEN
        IF NEW.event_kind='USE_REVERSAL' THEN
            RAISE EXCEPTION 'USE_REVERSAL requires cancellation authority' USING ERRCODE='23514';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.event_kind NOT IN ('RELEASE','USE_REVERSAL') OR NEW.quantity_minutes <= 0
        OR NEW.prior_event_ref IS NULL
        OR (NEW.tenant_id,NEW.company_id,NEW.employee_ref,NEW.leave_class)
            IS DISTINCT FROM (receipt.tenant_id,receipt.company_id,receipt.employee_ref,receipt.leave_class)
    THEN
        RAISE EXCEPTION 'Cancellation ledger scope or kind differs' USING ERRCODE='23514';
    END IF;
    SELECT count(*) INTO matches
        FROM jsonb_array_elements(receipt.authority_receipt_json->'targets') AS x
        WHERE x->>(CASE WHEN NEW.event_kind='RELEASE' THEN 'release_event_id' ELSE 'use_reversal_event_id' END)
            =NEW.leave_event_id;
    IF matches <> 1 THEN
        RAISE EXCEPTION 'Cancellation target identity is not unique' USING ERRCODE='23514';
    END IF;
    SELECT x INTO target
        FROM jsonb_array_elements(receipt.authority_receipt_json->'targets') AS x
        WHERE x->>(CASE WHEN NEW.event_kind='RELEASE' THEN 'release_event_id' ELSE 'use_reversal_event_id' END)
            =NEW.leave_event_id;
    IF (target->>'quantity_minutes') IS DISTINCT FROM NEW.quantity_minutes::text
        OR target->>(CASE WHEN NEW.event_kind='RELEASE' THEN 'original_reserve_event_id' ELSE 'original_use_event_id' END)
            IS DISTINCT FROM NEW.prior_event_ref
        OR target->>(CASE WHEN NEW.event_kind='RELEASE' THEN 'release_effective_date' ELSE 'use_reversal_effective_date' END)
            IS DISTINCT FROM NEW.effective_date::text
    THEN
        RAISE EXCEPTION 'Cancellation target content differs' USING ERRCODE='23514';
    END IF;
    original_kind := CASE WHEN NEW.event_kind='RELEASE' THEN 'RESERVE' ELSE 'USE' END;
    SELECT e.* INTO original FROM hr_leave_balance_event e
        JOIN hr_approval_effect_receipt r ON r.effect_receipt_id=e.effect_receipt_id
        WHERE e.leave_event_id=NEW.prior_event_ref AND e.event_kind=original_kind
            AND r.source_schema_version='eos.hr-approved-effect.v2'
            AND r.canonical_operation_id='HR.LEAVE.REQUEST'
            AND (e.tenant_id,e.company_id,e.employee_ref,e.leave_class)
                =(NEW.tenant_id,NEW.company_id,NEW.employee_ref,NEW.leave_class)
            AND (r.entitlement_period_start,r.entitlement_period_end)
                =(receipt.entitlement_period_start,receipt.entitlement_period_end)
            AND r.effect_id=target->'original'->>'effect_id'
            AND r.effect_semantic_hash=target->'original'->>'effect_semantic_hash';
    IF NOT FOUND OR NEW.quantity_minutes > original.quantity_minutes THEN
        RAISE EXCEPTION 'Cancellation original event is unproven or insufficient' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_hr_cancellation_ledger_binding
BEFORE INSERT ON hr_leave_balance_event
FOR EACH ROW EXECUTE FUNCTION hr_validate_cancellation_ledger_entry();

CREATE FUNCTION hr_require_cancellation_compensation_pairs()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    actual_count INTEGER;
BEGIN
    IF NEW.canonical_operation_id='HR.LEAVE.CANCEL' THEN
        SELECT count(*) INTO actual_count FROM hr_leave_balance_event
            WHERE effect_receipt_id=NEW.effect_receipt_id;
        IF actual_count <> 2 * jsonb_array_length(NEW.authority_receipt_json->'targets') THEN
            RAISE EXCEPTION 'Cancellation receipt requires every compensation pair' USING ERRCODE='23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE CONSTRAINT TRIGGER trg_hr_cancellation_pairs_atomic
AFTER INSERT ON hr_approval_effect_receipt
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION hr_require_cancellation_compensation_pairs();

INSERT INTO schema_migrations(version,description) VALUES
    ('2710_hr_leave_cancellation_contract','Additive cancellation authority and immutable compensation bindings');
COMMIT;
