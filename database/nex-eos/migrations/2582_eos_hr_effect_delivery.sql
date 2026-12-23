BEGIN;
ALTER TABLE eos_outbox ADD COLUMN next_attempt_at TIMESTAMPTZ;
ALTER TABLE eos_outbox ADD COLUMN last_error_code VARCHAR(128);
ALTER TABLE eos_outbox ADD COLUMN blocked_at TIMESTAMPTZ;
ALTER TABLE eos_outbox DROP CONSTRAINT ck_eos_outbox_delivery_state;
ALTER TABLE eos_outbox ADD CONSTRAINT ck_eos_outbox_delivery_state
    CHECK (delivery_state IN ('PENDING','PUBLISHED','BLOCKED'));
ALTER TABLE eos_outbox DROP CONSTRAINT ck_eos_outbox_published;
ALTER TABLE eos_outbox ADD CONSTRAINT ck_eos_outbox_published CHECK (
    (delivery_state IN ('PENDING','BLOCKED') AND published_at IS NULL)
    OR (delivery_state = 'PUBLISHED' AND published_at IS NOT NULL)
);

CREATE FUNCTION eos_protect_hr_effect_source() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF TG_TABLE_NAME = 'eos_business_operation' THEN
        IF OLD.commit_state = 'COMMITTED' AND OLD.result_json ? 'hr_effect_authority' THEN
            RAISE EXCEPTION 'committed HR effect source is immutable';
        END IF;
    ELSIF OLD.event_type = 'HR.APPROVAL_EFFECT_APPROVED.v1' THEN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'HR effect outbox identity is immutable';
        END IF;
        IF ROW(NEW.outbox_id,NEW.tenant_id,NEW.event_id,NEW.business_operation_id,NEW.event_type,NEW.event_payload,NEW.event_payload_hash)
            IS DISTINCT FROM ROW(OLD.outbox_id,OLD.tenant_id,OLD.event_id,OLD.business_operation_id,OLD.event_type,OLD.event_payload,OLD.event_payload_hash) THEN
            RAISE EXCEPTION 'HR effect outbox payload is immutable';
        END IF;
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER trg_eos_hr_effect_source_immutable BEFORE UPDATE OR DELETE ON eos_business_operation
    FOR EACH ROW EXECUTE FUNCTION eos_protect_hr_effect_source();
CREATE TRIGGER trg_eos_hr_effect_outbox_immutable BEFORE UPDATE OR DELETE ON eos_outbox
    FOR EACH ROW EXECUTE FUNCTION eos_protect_hr_effect_source();
INSERT INTO schema_migrations(version,description) VALUES
    ('2582_eos_hr_effect_delivery','HR terminal child authority and bounded outbox delivery');
COMMIT;
