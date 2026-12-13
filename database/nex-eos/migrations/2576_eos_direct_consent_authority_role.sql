BEGIN;

ALTER TABLE eos_approval_line_entry
    DROP CONSTRAINT IF EXISTS ck_eos_approval_line_entry_routing;

ALTER TABLE eos_approval_line_entry
    ADD CONSTRAINT ck_eos_approval_line_entry_routing CHECK (
        (
            line_type = 'APPROVAL'
            AND routing_mode = 'ORGANIZATION_LADDER'
            AND position_type IS NOT NULL
            AND principal_ref IS NOT NULL
            AND authority_role IS NULL
            AND mandatory = TRUE
        )
        OR (
            line_type = 'CONSENT'
            AND position_type IS NULL
            AND (
                (
                    routing_mode = 'DIRECT_PRINCIPAL'
                    AND principal_ref IS NOT NULL
                    AND authority_role IS NOT NULL
                )
                OR (
                    routing_mode = 'AUTHORITY_ROLE'
                    AND principal_ref IS NULL
                    AND authority_role IS NOT NULL
                )
            )
            AND mandatory = TRUE
        )
        OR (
            line_type = 'REFERENCE'
            AND routing_mode = 'REFERENCE'
            AND position_type IS NULL
            AND principal_ref IS NOT NULL
            AND authority_role IS NULL
            AND mandatory = FALSE
        )
    );

INSERT INTO schema_migrations (version, description)
VALUES (
    '2576_eos_direct_consent_authority_role',
    'Preserve functional authority role on direct consent selections'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
