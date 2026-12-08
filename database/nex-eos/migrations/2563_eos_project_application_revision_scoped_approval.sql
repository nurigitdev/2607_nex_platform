BEGIN;

DROP TRIGGER IF EXISTS trg_eos_project_app_decision_immutable
    ON eos_project_app_decision;
DROP TRIGGER IF EXISTS trg_eos_project_app_approval_lifecycle
    ON eos_project_app_approval;

ALTER TABLE eos_project_app_approval
    ADD COLUMN IF NOT EXISTS approval_case_id UUID NULL,
    ADD COLUMN IF NOT EXISTS application_revision INTEGER NULL;

UPDATE eos_project_app_approval AS approval
SET approval_case_id = approval.application_id,
    application_revision = application.current_revision
FROM eos_project_application AS application
WHERE application.tenant_id = approval.tenant_id
  AND application.application_id = approval.application_id
  AND (
      approval.approval_case_id IS NULL
      OR approval.application_revision IS NULL
  );

ALTER TABLE eos_project_app_approval
    ALTER COLUMN approval_case_id SET NOT NULL,
    ALTER COLUMN application_revision SET NOT NULL;

ALTER TABLE eos_project_app_decision
    ADD COLUMN IF NOT EXISTS approval_case_id UUID NULL,
    ADD COLUMN IF NOT EXISTS application_revision INTEGER NULL;

UPDATE eos_project_app_decision AS decision
SET approval_case_id = approval.approval_case_id,
    application_revision = approval.application_revision
FROM eos_project_app_approval AS approval
WHERE approval.tenant_id = decision.tenant_id
  AND approval.application_id = decision.application_id
  AND (
      decision.approval_case_id IS NULL
      OR decision.application_revision IS NULL
  );

ALTER TABLE eos_project_app_decision
    ALTER COLUMN approval_case_id SET NOT NULL,
    ALTER COLUMN application_revision SET NOT NULL;

ALTER TABLE eos_project_app_decision
    DROP CONSTRAINT IF EXISTS fk_eos_project_app_decision_approval,
    DROP CONSTRAINT IF EXISTS pk_eos_project_app_decision;

ALTER TABLE eos_project_app_approval
    DROP CONSTRAINT IF EXISTS pk_eos_project_app_approval;

ALTER TABLE eos_project_app_approval
    ADD CONSTRAINT pk_eos_project_app_approval PRIMARY KEY (
        tenant_id, approval_case_id
    ),
    ADD CONSTRAINT ux_eos_project_app_approval_revision UNIQUE (
        tenant_id, application_id, application_revision
    ),
    ADD CONSTRAINT ux_eos_project_app_approval_case_lineage UNIQUE (
        tenant_id, approval_case_id, application_id, application_revision
    ),
    ADD CONSTRAINT ck_eos_project_app_approval_revision CHECK (
        application_revision > 0
    );

ALTER TABLE eos_project_app_decision
    ADD CONSTRAINT pk_eos_project_app_decision PRIMARY KEY (
        tenant_id, approval_case_id, stage_order
    ),
    ADD CONSTRAINT fk_eos_project_app_decision_approval FOREIGN KEY (
        tenant_id, approval_case_id, application_id, application_revision
    ) REFERENCES eos_project_app_approval (
        tenant_id, approval_case_id, application_id, application_revision
    ),
    ADD CONSTRAINT ck_eos_project_app_decision_revision CHECK (
        application_revision > 0
    );

CREATE INDEX IF NOT EXISTS ix_eos_project_app_approval_application_revision
    ON eos_project_app_approval (
        tenant_id, application_id, application_revision
    );

CREATE INDEX IF NOT EXISTS ix_eos_project_app_decision_application_revision
    ON eos_project_app_decision (
        tenant_id, application_id, application_revision, stage_order
    );

CREATE OR REPLACE FUNCTION eos_guard_project_application_lifecycle()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.project_request_code IS DISTINCT FROM OLD.project_request_code
       OR NEW.tenant_code IS DISTINCT FROM OLD.tenant_code
       OR NEW.code_year IS DISTINCT FROM OLD.code_year
       OR NEW.applicant_subject_id IS DISTINCT FROM OLD.applicant_subject_id
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'Project application identity is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF NEW.state <> OLD.state AND NOT (
        (OLD.state = 'DRAFT' AND NEW.state = 'SUBMITTED')
        OR
        (OLD.state = 'SUBMITTED' AND NEW.state IN ('APPROVED', 'REJECTED'))
        OR
        (OLD.state = 'REJECTED' AND NEW.state = 'DRAFT')
    ) THEN
        RAISE EXCEPTION 'Project application state transition is invalid'
            USING ERRCODE = '23514';
    END IF;
    IF NEW.current_revision <> OLD.current_revision
       AND (
           OLD.state NOT IN ('DRAFT', 'REJECTED')
           OR NEW.state <> 'DRAFT'
           OR NEW.current_revision <> OLD.current_revision + 1
       ) THEN
        RAISE EXCEPTION 'Project application revision transition is invalid'
            USING ERRCODE = '23514';
    END IF;
    IF (
        NEW.project_owner_subject_id IS DISTINCT FROM OLD.project_owner_subject_id
        OR NEW.project_manager_subject_id IS DISTINCT FROM OLD.project_manager_subject_id
    ) AND (
        OLD.state NOT IN ('DRAFT', 'REJECTED')
        OR NEW.state <> 'DRAFT'
        OR NEW.current_revision <> OLD.current_revision + 1
    ) THEN
        RAISE EXCEPTION 'Project parties may change only in a new DRAFT revision'
            USING ERRCODE = '23514';
    END IF;
    IF OLD.state = 'REJECTED' AND NEW.state = 'DRAFT' AND (
        NEW.current_revision <> OLD.current_revision + 1
        OR NEW.submitted_at IS NOT NULL
        OR NEW.decided_at IS NOT NULL
        OR NEW.approved_project_id IS NOT NULL
        OR NEW.approved_project_code IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'Rejected Project re-entry must create a clean DRAFT revision'
            USING ERRCODE = '23514';
    END IF;
    IF NEW.version <> OLD.version + 1 THEN
        RAISE EXCEPTION 'Project application version must advance by one'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION eos_guard_project_app_approval_lifecycle()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.approval_case_id IS DISTINCT FROM OLD.approval_case_id
       OR NEW.application_id IS DISTINCT FROM OLD.application_id
       OR NEW.application_revision IS DISTINCT FROM OLD.application_revision
       OR NEW.approval_policy_id IS DISTINCT FROM OLD.approval_policy_id
       OR NEW.policy_version IS DISTINCT FROM OLD.policy_version
       OR NEW.policy_hash IS DISTINCT FROM OLD.policy_hash
       OR NEW.approval_hash IS DISTINCT FROM OLD.approval_hash
       OR NEW.requester_subject_id IS DISTINCT FROM OLD.requester_subject_id
       OR NEW.stage_count IS DISTINCT FROM OLD.stage_count
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'Project application approval identity is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF NEW.version <> OLD.version + 1 THEN
        RAISE EXCEPTION 'Project application approval version must advance by one'
            USING ERRCODE = '23514';
    END IF;
    IF OLD.state <> 'PENDING' THEN
        RAISE EXCEPTION 'Terminal Project application approval is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF NEW.state = 'PENDING'
       AND NEW.active_stage_order <> OLD.active_stage_order + 1 THEN
        RAISE EXCEPTION 'Project committee stage must advance by one'
            USING ERRCODE = '23514';
    END IF;
    IF NEW.state NOT IN ('PENDING', 'APPROVED', 'REJECTED') THEN
        RAISE EXCEPTION 'Project application approval transition is invalid'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_eos_project_app_decision_immutable
BEFORE UPDATE OR DELETE ON eos_project_app_decision
FOR EACH ROW EXECUTE FUNCTION eos_guard_project_app_decision_immutable();

CREATE TRIGGER trg_eos_project_app_approval_lifecycle
BEFORE UPDATE ON eos_project_app_approval
FOR EACH ROW EXECUTE FUNCTION eos_guard_project_app_approval_lifecycle();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2563_eos_project_application_revision_scoped_approval',
    'Revision-scoped Project approval cases and immutable case decision lineage'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
