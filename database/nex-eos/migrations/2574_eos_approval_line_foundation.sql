BEGIN;

ALTER TABLE eos_approval_policy_stage
    ADD COLUMN IF NOT EXISTS line_type VARCHAR(16) NULL,
    ADD COLUMN IF NOT EXISTS line_order INTEGER NULL;

UPDATE eos_approval_policy_stage
SET line_type = CASE
        WHEN routing_mode = 'AUTHORITY_ROLE' THEN 'CONSENT'
        ELSE 'APPROVAL'
    END
WHERE line_type IS NULL;

WITH ranked AS (
    SELECT
        tenant_id,
        approval_policy_id,
        stage_order,
        ROW_NUMBER() OVER (
            PARTITION BY tenant_id, approval_policy_id, line_type
            ORDER BY stage_order
        ) AS resolved_line_order
    FROM eos_approval_policy_stage
)
UPDATE eos_approval_policy_stage AS stage
SET line_order = ranked.resolved_line_order
FROM ranked
WHERE stage.tenant_id = ranked.tenant_id
  AND stage.approval_policy_id = ranked.approval_policy_id
  AND stage.stage_order = ranked.stage_order
  AND stage.line_order IS NULL;

ALTER TABLE eos_approval_policy_stage
    ALTER COLUMN line_type SET NOT NULL,
    ALTER COLUMN line_order SET NOT NULL,
    ALTER COLUMN position_type DROP NOT NULL,
    DROP CONSTRAINT IF EXISTS ux_eos_approval_policy_stage_position,
    DROP CONSTRAINT IF EXISTS ck_eos_approval_policy_stage_order,
    DROP CONSTRAINT IF EXISTS ck_eos_approval_policy_stage_position,
    DROP CONSTRAINT IF EXISTS ck_eos_approval_policy_stage_routing,
    DROP CONSTRAINT IF EXISTS ck_eos_approval_policy_stage_line_type,
    DROP CONSTRAINT IF EXISTS ck_eos_approval_policy_stage_line_order;

UPDATE eos_approval_policy_stage
SET position_type = NULL
WHERE line_type = 'CONSENT';

ALTER TABLE eos_approval_policy_stage
    ADD CONSTRAINT ck_eos_approval_policy_stage_order CHECK (
        stage_order BETWEEN 1 AND 9
    ),
    ADD CONSTRAINT ck_eos_approval_policy_stage_line_type CHECK (
        line_type IN ('APPROVAL', 'CONSENT')
    ),
    ADD CONSTRAINT ck_eos_approval_policy_stage_line_order CHECK (
        (line_type = 'APPROVAL' AND line_order BETWEEN 1 AND 4)
        OR (line_type = 'CONSENT' AND line_order BETWEEN 1 AND 5)
    ),
    ADD CONSTRAINT ck_eos_approval_policy_stage_routing CHECK (
        (
            line_type = 'APPROVAL'
            AND routing_mode = 'ORGANIZATION_LADDER'
            AND position_type IN (
                'PART_LEAD', 'TEAM_LEAD', 'GROUP_LEAD', 'CEO', 'CHAIRMAN'
            )
            AND authority_role IS NULL
        )
        OR (
            line_type = 'CONSENT'
            AND routing_mode = 'AUTHORITY_ROLE'
            AND position_type IS NULL
            AND authority_role IS NOT NULL
            AND char_length(authority_role) BETWEEN 1 AND 64
        )
    );

CREATE UNIQUE INDEX IF NOT EXISTS ux_eos_approval_policy_stage_line_order
    ON eos_approval_policy_stage (
        tenant_id, approval_policy_id, line_type, line_order
    );

CREATE UNIQUE INDEX IF NOT EXISTS ux_eos_approval_policy_stage_approval_position
    ON eos_approval_policy_stage (
        tenant_id, approval_policy_id, position_type
    )
    WHERE line_type = 'APPROVAL';

CREATE UNIQUE INDEX IF NOT EXISTS ux_eos_approval_policy_stage_consent_role
    ON eos_approval_policy_stage (
        tenant_id, approval_policy_id, authority_role
    )
    WHERE line_type = 'CONSENT';

ALTER TABLE eos_approval_instance
    DROP CONSTRAINT IF EXISTS ck_eos_approval_instance_stage_count,
    ADD CONSTRAINT ck_eos_approval_instance_stage_count CHECK (
        stage_count BETWEEN 1 AND 9
    );

ALTER TABLE eos_approval_stage
    ADD COLUMN IF NOT EXISTS line_type VARCHAR(16) NOT NULL DEFAULT 'APPROVAL',
    ADD COLUMN IF NOT EXISTS line_order INTEGER NULL,
    ADD COLUMN IF NOT EXISTS routing_mode VARCHAR(32) NOT NULL
        DEFAULT 'ORGANIZATION_LADDER',
    ADD COLUMN IF NOT EXISTS authority_role VARCHAR(64) NULL;

UPDATE eos_approval_stage
SET line_order = stage_order
WHERE line_order IS NULL;

ALTER TABLE eos_approval_stage
    ALTER COLUMN line_order SET NOT NULL,
    ALTER COLUMN position_type DROP NOT NULL,
    DROP CONSTRAINT IF EXISTS ck_eos_approval_stage_order,
    DROP CONSTRAINT IF EXISTS ck_eos_approval_stage_policy_order,
    DROP CONSTRAINT IF EXISTS ck_eos_approval_stage_position,
    DROP CONSTRAINT IF EXISTS ck_eos_approval_stage_line;

ALTER TABLE eos_approval_stage
    ADD CONSTRAINT ck_eos_approval_stage_order CHECK (
        stage_order BETWEEN 1 AND 9
    ),
    ADD CONSTRAINT ck_eos_approval_stage_policy_order CHECK (
        policy_stage_order BETWEEN 1 AND 9
    ),
    ADD CONSTRAINT ck_eos_approval_stage_line CHECK (
        (
            line_type = 'APPROVAL'
            AND line_order BETWEEN 1 AND 4
            AND routing_mode = 'ORGANIZATION_LADDER'
            AND position_type IS NOT NULL
            AND authority_role IS NULL
        )
        OR (
            line_type = 'CONSENT'
            AND line_order BETWEEN 1 AND 5
            AND routing_mode = 'AUTHORITY_ROLE'
            AND position_type IS NULL
            AND authority_role IS NOT NULL
        )
    );

ALTER TABLE eos_scoped_approval_case
    DROP CONSTRAINT IF EXISTS ck_eos_scoped_approval_stage_count,
    ADD CONSTRAINT ck_eos_scoped_approval_stage_count CHECK (
        stage_count BETWEEN 1 AND 9
    );

ALTER TABLE eos_scoped_approval_nomination
    ADD COLUMN IF NOT EXISTS line_type VARCHAR(16) NOT NULL DEFAULT 'APPROVAL',
    ADD COLUMN IF NOT EXISTS line_order INTEGER NULL;

UPDATE eos_scoped_approval_nomination
SET line_order = stage_order
WHERE line_order IS NULL;

ALTER TABLE eos_scoped_approval_nomination
    ALTER COLUMN line_order SET NOT NULL,
    ALTER COLUMN position_type DROP NOT NULL,
    DROP CONSTRAINT IF EXISTS ck_eos_scoped_nomination_stage,
    DROP CONSTRAINT IF EXISTS ck_eos_scoped_nomination_line;

ALTER TABLE eos_scoped_approval_nomination
    ADD CONSTRAINT ck_eos_scoped_nomination_stage CHECK (
        stage_order BETWEEN 1 AND 9
    ),
    ADD CONSTRAINT ck_eos_scoped_nomination_line CHECK (
        (line_type = 'APPROVAL' AND line_order BETWEEN 1 AND 4)
        OR (line_type = 'CONSENT' AND line_order BETWEEN 1 AND 5)
    );

ALTER TABLE eos_project_app_approval
    DROP CONSTRAINT IF EXISTS ck_eos_project_app_approval_stage_count,
    ADD CONSTRAINT ck_eos_project_app_approval_stage_count CHECK (
        stage_count BETWEEN 1 AND 9
    );

DROP TRIGGER IF EXISTS trg_eos_project_app_stage_binding_immutable
    ON eos_project_app_stage_binding;

ALTER TABLE eos_project_app_stage_binding
    ADD COLUMN IF NOT EXISTS line_type VARCHAR(16) NULL,
    ADD COLUMN IF NOT EXISTS line_order INTEGER NULL;

UPDATE eos_project_app_stage_binding AS binding
SET line_type = stage.line_type,
    line_order = stage.line_order
FROM eos_project_app_approval AS approval
JOIN eos_approval_policy_stage AS stage
  ON stage.tenant_id = approval.tenant_id
 AND stage.approval_policy_id = approval.approval_policy_id
WHERE binding.tenant_id = approval.tenant_id
  AND binding.approval_case_id = approval.approval_case_id
  AND binding.stage_order = stage.stage_order
  AND (binding.line_type IS NULL OR binding.line_order IS NULL);

UPDATE eos_project_app_stage_binding
SET line_type = COALESCE(line_type, 'APPROVAL'),
    line_order = COALESCE(line_order, stage_order);

ALTER TABLE eos_project_app_stage_binding
    ALTER COLUMN line_type SET NOT NULL,
    ALTER COLUMN line_order SET NOT NULL,
    DROP CONSTRAINT IF EXISTS ck_eos_project_app_stage_binding_stage,
    DROP CONSTRAINT IF EXISTS ck_eos_project_app_stage_binding_routing,
    DROP CONSTRAINT IF EXISTS ck_eos_project_app_stage_binding_versions,
    DROP CONSTRAINT IF EXISTS ck_eos_project_app_stage_binding_line;

ALTER TABLE eos_project_app_stage_binding
    ADD CONSTRAINT ck_eos_project_app_stage_binding_stage CHECK (
        stage_order BETWEEN 1 AND 9
    ),
    ADD CONSTRAINT ck_eos_project_app_stage_binding_line CHECK (
        (line_type = 'APPROVAL' AND line_order BETWEEN 1 AND 4)
        OR (line_type = 'CONSENT' AND line_order BETWEEN 1 AND 5)
    ),
    ADD CONSTRAINT ck_eos_project_app_stage_binding_routing CHECK (
        (
            line_type = 'APPROVAL'
            AND routing_mode = 'ORGANIZATION_LADDER'
            AND required_authority_role_ref IS NULL
            AND target_approver_ref IS NOT NULL
            AND target_org_scope_ref IS NOT NULL
            AND position_id IS NOT NULL
            AND position_assignment_id IS NOT NULL
            AND position_assignment_version > 0
            AND org_unit_version > 0
            AND scope_membership_id IS NOT NULL
            AND scope_membership_version > 0
        )
        OR (
            line_type = 'CONSENT'
            AND routing_mode = 'AUTHORITY_ROLE'
            AND required_authority_role_ref IS NOT NULL
            AND target_approver_ref IS NULL
            AND target_org_scope_ref IS NULL
            AND position_id IS NULL
            AND position_assignment_id IS NULL
            AND position_assignment_version IS NULL
            AND org_unit_version IS NULL
            AND scope_membership_id IS NULL
            AND scope_membership_version IS NULL
        )
    );

CREATE OR REPLACE FUNCTION eos_guard_project_app_stage_binding_immutable()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Project committee stage bindings are immutable'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER trg_eos_project_app_stage_binding_immutable
BEFORE UPDATE OR DELETE ON eos_project_app_stage_binding
FOR EACH ROW EXECUTE FUNCTION eos_guard_project_app_stage_binding_immutable();

DROP TRIGGER IF EXISTS trg_eos_project_app_decision_immutable
    ON eos_project_app_decision;

ALTER TABLE eos_project_app_decision
    ADD COLUMN IF NOT EXISTS line_type VARCHAR(16) NULL,
    ADD COLUMN IF NOT EXISTS line_order INTEGER NULL;

UPDATE eos_project_app_decision AS decision
SET line_type = binding.line_type,
    line_order = binding.line_order
FROM eos_project_app_stage_binding AS binding
WHERE decision.tenant_id = binding.tenant_id
  AND decision.approval_case_id = binding.approval_case_id
  AND decision.stage_order = binding.stage_order
  AND (decision.line_type IS NULL OR decision.line_order IS NULL);

UPDATE eos_project_app_decision
SET line_type = COALESCE(line_type, 'APPROVAL'),
    line_order = COALESCE(line_order, stage_order);

ALTER TABLE eos_project_app_decision
    ALTER COLUMN line_type SET NOT NULL,
    ALTER COLUMN line_order SET NOT NULL,
    DROP CONSTRAINT IF EXISTS ck_eos_project_app_decision_stage,
    DROP CONSTRAINT IF EXISTS ck_eos_project_app_decision_line;

ALTER TABLE eos_project_app_decision
    ADD CONSTRAINT ck_eos_project_app_decision_stage CHECK (
        stage_order BETWEEN 1 AND 9
    ),
    ADD CONSTRAINT ck_eos_project_app_decision_line CHECK (
        (line_type = 'APPROVAL' AND line_order BETWEEN 1 AND 4)
        OR (line_type = 'CONSENT' AND line_order BETWEEN 1 AND 5)
    );

CREATE OR REPLACE FUNCTION eos_guard_project_app_decision_immutable()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Project application approval decisions are immutable'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER trg_eos_project_app_decision_immutable
BEFORE UPDATE OR DELETE ON eos_project_app_decision
FOR EACH ROW EXECUTE FUNCTION eos_guard_project_app_decision_immutable();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2574_eos_approval_line_foundation',
    'EOS organizational approval, consent, and reference-line foundation'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
