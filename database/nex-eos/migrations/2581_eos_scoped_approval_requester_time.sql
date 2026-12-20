BEGIN;

CREATE INDEX IF NOT EXISTS ix_eos_scoped_approval_requester_time
    ON eos_scoped_approval_case (
        tenant_id,
        purpose,
        requester_id,
        created_at,
        case_id
    );

INSERT INTO schema_migrations (version, description)
VALUES (
    '2581_eos_scoped_approval_requester_time',
    'Bound organization-scoped approval submission queries by requester and time'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
