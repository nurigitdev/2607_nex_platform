BEGIN;

ALTER TABLE eos_outbox ADD COLUMN recovery_history JSONB NOT NULL DEFAULT '[]'::jsonb
    CHECK (jsonb_typeof(recovery_history) = 'array' AND jsonb_array_length(recovery_history) <= 32);

CREATE FUNCTION eos_protect_outbox_recovery_history() RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE prior_count INTEGER := jsonb_array_length(OLD.recovery_history);
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF prior_count > 0 THEN RAISE EXCEPTION 'outbox recovery history is immutable'; END IF;
        RETURN OLD;
    END IF;
    IF jsonb_array_length(NEW.recovery_history) < prior_count
       OR EXISTS (SELECT 1 FROM generate_series(0, prior_count-1) i
                  WHERE NEW.recovery_history->i IS DISTINCT FROM OLD.recovery_history->i) THEN
        RAISE EXCEPTION 'outbox recovery history is append-only';
    END IF;
    IF NEW.attempt_count < OLD.attempt_count THEN
        RAISE EXCEPTION 'outbox total attempts cannot decrease';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER trg_eos_outbox_recovery_history BEFORE UPDATE OR DELETE ON eos_outbox
    FOR EACH ROW EXECUTE FUNCTION eos_protect_outbox_recovery_history();

INSERT INTO schema_migrations(version,description) VALUES
    ('2584_eos_outbox_recovery_history','Append-only explicit outbox recovery provenance');
COMMIT;
