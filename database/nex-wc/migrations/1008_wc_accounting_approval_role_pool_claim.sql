BEGIN;

ALTER TABLE wc_approval_work_item
    ADD COLUMN IF NOT EXISTS routing_mode TEXT NOT NULL DEFAULT 'LEGACY_TARGETS',
    ADD COLUMN IF NOT EXISTS required_authority_role_ref TEXT NULL,
    ADD COLUMN IF NOT EXISTS requester_subject_ref TEXT NULL;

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
    );

CREATE TABLE IF NOT EXISTS wc_approval_claim (
    tenant_id TEXT NOT NULL,
    approval_work_item_id UUID NOT NULL,
    claim_id UUID NOT NULL,
    claimed_by TEXT NOT NULL,
    client_command_id UUID NOT NULL,
    authority_role_ref TEXT NOT NULL,
    oa_decision_ref TEXT NOT NULL,
    authorization_revision_hash TEXT NOT NULL
        CHECK (authorization_revision_hash ~ '^sha256:[0-9a-f]{64}$'),
    authorization_checked_at TIMESTAMPTZ NOT NULL,
    claimed_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (tenant_id, approval_work_item_id),
    CONSTRAINT ux_wc_approval_claim_id UNIQUE (tenant_id, claim_id),
    CONSTRAINT ux_wc_approval_claim_command UNIQUE (tenant_id, client_command_id),
    CONSTRAINT fk_wc_approval_claim_work FOREIGN KEY (
        tenant_id, approval_work_item_id
    ) REFERENCES wc_approval_work_item (tenant_id, approval_work_item_id)
);

CREATE INDEX IF NOT EXISTS ix_wc_approval_claim_principal
    ON wc_approval_claim (tenant_id, claimed_by, claimed_at DESC);

INSERT INTO schema_migrations (version, description)
VALUES (
    '1008_wc_accounting_approval_role_pool_claim',
    'WC atomic accounting approval role-pool human claim'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
