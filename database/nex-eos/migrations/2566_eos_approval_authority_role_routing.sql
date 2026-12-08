BEGIN;

ALTER TABLE eos_approval_policy_stage
    ADD COLUMN IF NOT EXISTS routing_mode TEXT NOT NULL
        DEFAULT 'ORGANIZATION_LADDER',
    ADD COLUMN IF NOT EXISTS authority_role TEXT NULL;

ALTER TABLE eos_scoped_approval_case
    ALTER COLUMN target_role_ref TYPE VARCHAR(64);

ALTER TABLE eos_approval_policy_stage
    DROP CONSTRAINT IF EXISTS ck_eos_approval_policy_stage_routing;

ALTER TABLE eos_approval_policy_stage
    ADD CONSTRAINT ck_eos_approval_policy_stage_routing CHECK (
        (routing_mode = 'ORGANIZATION_LADDER' AND authority_role IS NULL)
        OR (
            routing_mode = 'AUTHORITY_ROLE'
            AND authority_role IS NOT NULL
            AND char_length(authority_role) BETWEEN 1 AND 64
        )
    );

INSERT INTO schema_migrations (version, description)
VALUES (
    '2566_eos_approval_authority_role_routing',
    'EOS approval policy authority-role routing contract'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
