BEGIN;

CREATE OR REPLACE FUNCTION eos_require_matching_organization_history()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    matched BOOLEAN := FALSE;
BEGIN
    IF TG_TABLE_NAME = 'eos_org_unit' THEN
        SELECT EXISTS (
            SELECT 1
            FROM eos_org_unit_history history
            WHERE history.tenant_id = NEW.tenant_id
              AND history.org_unit_id = NEW.org_unit_id
              AND history.source_version = NEW.version
              AND history.org_unit_code = NEW.org_unit_code
              AND history.name = NEW.name
              AND history.org_unit_type = NEW.org_unit_type
              AND history.parent_org_unit_id IS NOT DISTINCT FROM NEW.parent_org_unit_id
              AND history.org_status = NEW.status
              AND history.unit_valid_from = NEW.effective_from
              AND history.unit_valid_to IS NOT DISTINCT FROM NEW.effective_until
        ) INTO matched;
    ELSIF TG_TABLE_NAME = 'eos_org_membership' THEN
        SELECT EXISTS (
            SELECT 1
            FROM eos_org_membership_history history
            WHERE history.tenant_id = NEW.tenant_id
              AND history.org_membership_id = NEW.org_membership_id
              AND history.source_version = NEW.version
              AND history.org_unit_id = NEW.org_unit_id
              AND history.principal_ref_type = NEW.principal_ref_type
              AND history.principal_id = NEW.principal_id
              AND history.membership_kind = NEW.membership_kind
              AND history.membership_status = NEW.status
              AND history.membership_valid_from = NEW.effective_from
              AND history.membership_valid_to IS NOT DISTINCT FROM NEW.effective_until
        ) INTO matched;
    ELSIF TG_TABLE_NAME = 'eos_position_assignment' THEN
        SELECT EXISTS (
            SELECT 1
            FROM eos_position_assignment_history history
            JOIN eos_position position
              ON position.tenant_id = NEW.tenant_id
             AND position.position_id = NEW.position_id
            WHERE history.tenant_id = NEW.tenant_id
              AND history.position_assignment_id = NEW.position_assignment_id
              AND history.source_version = NEW.version
              AND history.position_id = NEW.position_id
              AND history.position_type = position.position_type
              AND history.org_unit_id = position.org_unit_id
              AND history.principal_ref_type = NEW.principal_ref_type
              AND history.principal_id = NEW.principal_id
              AND history.assignment_status = NEW.status
              AND history.assignment_valid_from = NEW.effective_from
              AND history.assignment_valid_to IS NOT DISTINCT FROM NEW.effective_until
        ) INTO matched;
    END IF;

    IF NOT matched THEN
        RAISE EXCEPTION 'Organization projection mutation requires matching history'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION eos_reject_organization_projection_delete()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Organization projections use lifecycle transitions, not DELETE'
        USING ERRCODE = '55000';
END;
$$;

DROP TRIGGER IF EXISTS trg_eos_org_unit_history_required ON eos_org_unit;
CREATE CONSTRAINT TRIGGER trg_eos_org_unit_history_required
AFTER INSERT OR UPDATE ON eos_org_unit
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION eos_require_matching_organization_history();

DROP TRIGGER IF EXISTS trg_eos_org_membership_history_required
    ON eos_org_membership;
CREATE CONSTRAINT TRIGGER trg_eos_org_membership_history_required
AFTER INSERT OR UPDATE ON eos_org_membership
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION eos_require_matching_organization_history();

DROP TRIGGER IF EXISTS trg_eos_position_assignment_history_required
    ON eos_position_assignment;
CREATE CONSTRAINT TRIGGER trg_eos_position_assignment_history_required
AFTER INSERT OR UPDATE ON eos_position_assignment
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION eos_require_matching_organization_history();

DROP TRIGGER IF EXISTS trg_eos_org_unit_delete_rejected ON eos_org_unit;
CREATE TRIGGER trg_eos_org_unit_delete_rejected
BEFORE DELETE ON eos_org_unit
FOR EACH ROW EXECUTE FUNCTION eos_reject_organization_projection_delete();

DROP TRIGGER IF EXISTS trg_eos_org_membership_delete_rejected
    ON eos_org_membership;
CREATE TRIGGER trg_eos_org_membership_delete_rejected
BEFORE DELETE ON eos_org_membership
FOR EACH ROW EXECUTE FUNCTION eos_reject_organization_projection_delete();

DROP TRIGGER IF EXISTS trg_eos_position_assignment_delete_rejected
    ON eos_position_assignment;
CREATE TRIGGER trg_eos_position_assignment_delete_rejected
BEFORE DELETE ON eos_position_assignment
FOR EACH ROW EXECUTE FUNCTION eos_reject_organization_projection_delete();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2580_eos_organization_history_writer_guard',
    'Require organization projection mutations to commit with matching immutable history'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
