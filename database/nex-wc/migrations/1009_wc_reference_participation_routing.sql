BEGIN;

ALTER TABLE wc_approval_work_item
    DROP CONSTRAINT IF EXISTS ck_wc_aw_authority_routing;

ALTER TABLE wc_approval_work_item
    ADD CONSTRAINT ck_wc_aw_authority_routing CHECK (
        routing_mode = 'LEGACY_TARGETS'
        OR (
            routing_mode = 'DIRECT_PRINCIPAL'
            AND target_approver_ref IS NOT NULL
            AND required_authority_role_ref IS NOT NULL
            AND requester_subject_ref IS NOT NULL
        )
        OR (
            routing_mode = 'AUTHORITY_ROLE_POOL'
            AND target_approver_ref IS NULL
            AND required_authority_role_ref IS NOT NULL
            AND requester_subject_ref IS NOT NULL
        )
        OR (
            routing_mode = 'REFERENCE'
            AND target_approver_ref IS NOT NULL
            AND required_authority_role_ref IS NULL
            AND requester_subject_ref IS NOT NULL
        )
    );

INSERT INTO schema_migrations (version, description)
VALUES (
    '1009_wc_reference_participation_routing',
    'WC non-blocking reference participation through the existing approval inbox'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
