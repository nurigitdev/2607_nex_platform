BEGIN;

ALTER TABLE eos_project_app_approval
    ALTER COLUMN target_role_ref TYPE VARCHAR(64),
    ADD COLUMN IF NOT EXISTS budget_intent_hash VARCHAR(71) NULL,
    ADD COLUMN IF NOT EXISTS composite_approval_hash VARCHAR(71) NULL,
    ADD COLUMN IF NOT EXISTS expert_advisory_policy VARCHAR(16) NULL,
    ADD COLUMN IF NOT EXISTS expert_advisory_ref VARCHAR(128) NULL,
    ADD COLUMN IF NOT EXISTS expert_advisory_hash VARCHAR(71) NULL,
    ADD COLUMN IF NOT EXISTS expert_advisory_json TEXT NULL;

ALTER TABLE eos_project_app_approval
    DROP CONSTRAINT IF EXISTS ck_eos_project_app_approval_budget_composite;

ALTER TABLE eos_project_app_approval
    ADD CONSTRAINT ck_eos_project_app_approval_budget_composite CHECK (
        (
            budget_intent_hash IS NULL
            AND composite_approval_hash IS NULL
            AND expert_advisory_policy IS NULL
            AND expert_advisory_ref IS NULL
            AND expert_advisory_hash IS NULL
            AND expert_advisory_json IS NULL
        )
        OR (
            budget_intent_hash ~ '^sha256:[0-9a-f]{64}$'
            AND composite_approval_hash ~ '^sha256:[0-9a-f]{64}$'
            AND expert_advisory_policy IN ('DISABLED', 'OPTIONAL', 'REQUIRED')
            AND (
                (
                    expert_advisory_ref IS NULL
                    AND expert_advisory_hash IS NULL
                    AND expert_advisory_json IS NULL
                )
                OR (
                    expert_advisory_ref IS NOT NULL
                    AND expert_advisory_hash ~ '^sha256:[0-9a-f]{64}$'
                    AND expert_advisory_json IS NOT NULL
                )
            )
        )
    );

ALTER TABLE eos_project_app_stage_binding
    ALTER COLUMN target_role_ref TYPE VARCHAR(64),
    ADD COLUMN IF NOT EXISTS routing_mode VARCHAR(32) NOT NULL
        DEFAULT 'ORGANIZATION_LADDER',
    ADD COLUMN IF NOT EXISTS required_authority_role_ref VARCHAR(64) NULL,
    ALTER COLUMN target_approver_ref DROP NOT NULL,
    ALTER COLUMN target_org_scope_ref DROP NOT NULL,
    ALTER COLUMN position_id DROP NOT NULL,
    ALTER COLUMN position_assignment_id DROP NOT NULL,
    ALTER COLUMN position_assignment_version DROP NOT NULL,
    ALTER COLUMN org_unit_version DROP NOT NULL,
    ALTER COLUMN scope_membership_id DROP NOT NULL,
    ALTER COLUMN scope_membership_version DROP NOT NULL;

ALTER TABLE eos_project_app_stage_binding
    DROP CONSTRAINT IF EXISTS ck_eos_project_app_stage_binding_versions,
    DROP CONSTRAINT IF EXISTS ck_eos_project_app_stage_binding_routing;

ALTER TABLE eos_project_app_stage_binding
    ADD CONSTRAINT ck_eos_project_app_stage_binding_routing CHECK (
        (
            routing_mode = 'ORGANIZATION_LADDER'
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
            routing_mode = 'AUTHORITY_ROLE'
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

CREATE INDEX IF NOT EXISTS ix_eos_project_app_stage_binding_authority_role
    ON eos_project_app_stage_binding (
        tenant_id, required_authority_role_ref, stage_order
    )
    WHERE routing_mode = 'AUTHORITY_ROLE';

INSERT INTO schema_migrations (version, description)
VALUES (
    '2572_eos_project_budget_composite_approval',
    'Project initial Budget composite finance stage and Expert advisory binding'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
