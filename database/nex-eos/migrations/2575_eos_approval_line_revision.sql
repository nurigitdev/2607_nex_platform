BEGIN;

CREATE TABLE IF NOT EXISTS eos_approval_line_revision (
    tenant_id VARCHAR(128) NOT NULL,
    line_revision_id UUID NOT NULL,
    idempotency_key VARCHAR(256) NOT NULL,
    document_kind VARCHAR(64) NOT NULL,
    document_id VARCHAR(128) NOT NULL,
    document_revision INTEGER NOT NULL,
    document_hash VARCHAR(71) NOT NULL,
    approval_policy_id UUID NOT NULL,
    policy_version INTEGER NOT NULL,
    policy_hash VARCHAR(71) NOT NULL,
    requester_subject_id VARCHAR(128) NOT NULL,
    requester_org_authority_hash VARCHAR(71) NOT NULL,
    approval_count INTEGER NOT NULL,
    consent_count INTEGER NOT NULL,
    reference_count INTEGER NOT NULL,
    entry_count INTEGER NOT NULL,
    semantic_hash VARCHAR(71) NOT NULL,
    created_by VARCHAR(128) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_approval_line_revision PRIMARY KEY (
        tenant_id, line_revision_id
    ),
    CONSTRAINT ux_eos_approval_line_revision_idempotency UNIQUE (
        tenant_id, idempotency_key
    ),
    CONSTRAINT ux_eos_approval_line_revision_document UNIQUE (
        tenant_id, document_kind, document_id, document_revision
    ),
    CONSTRAINT ux_eos_approval_line_revision_hash UNIQUE (
        tenant_id, semantic_hash
    ),
    CONSTRAINT fk_eos_approval_line_revision_policy FOREIGN KEY (
        tenant_id, approval_policy_id
    ) REFERENCES eos_approval_policy (tenant_id, approval_policy_id),
    CONSTRAINT ck_eos_approval_line_revision_document_revision CHECK (
        document_revision > 0
    ),
    CONSTRAINT ck_eos_approval_line_revision_policy_version CHECK (
        policy_version > 0
    ),
    CONSTRAINT ck_eos_approval_line_revision_counts CHECK (
        approval_count BETWEEN 0 AND 4
        AND consent_count BETWEEN 0 AND 5
        AND reference_count BETWEEN 0 AND 5
        AND entry_count = approval_count + consent_count + reference_count
        AND approval_count + consent_count BETWEEN 1 AND 9
    ),
    CONSTRAINT ck_eos_approval_line_revision_hashes CHECK (
        document_hash ~ '^sha256:[0-9a-f]{64}$'
        AND policy_hash ~ '^sha256:[0-9a-f]{64}$'
        AND requester_org_authority_hash ~ '^sha256:[0-9a-f]{64}$'
        AND semantic_hash ~ '^sha256:[0-9a-f]{64}$'
    )
);

CREATE TABLE IF NOT EXISTS eos_approval_line_entry (
    tenant_id VARCHAR(128) NOT NULL,
    line_revision_id UUID NOT NULL,
    line_type VARCHAR(16) NOT NULL,
    line_order INTEGER NOT NULL,
    execution_order INTEGER NULL,
    routing_mode VARCHAR(32) NOT NULL,
    position_type VARCHAR(32) NULL,
    principal_ref VARCHAR(128) NULL,
    authority_role VARCHAR(64) NULL,
    mandatory BOOLEAN NOT NULL,
    manually_changed BOOLEAN NOT NULL,
    manual_change_reason VARCHAR(1000) NULL,
    authority_hash VARCHAR(71) NOT NULL,
    CONSTRAINT pk_eos_approval_line_entry PRIMARY KEY (
        tenant_id, line_revision_id, line_type, line_order
    ),
    CONSTRAINT fk_eos_approval_line_entry_revision FOREIGN KEY (
        tenant_id, line_revision_id
    ) REFERENCES eos_approval_line_revision (tenant_id, line_revision_id),
    CONSTRAINT ck_eos_approval_line_entry_type CHECK (
        line_type IN ('APPROVAL', 'CONSENT', 'REFERENCE')
    ),
    CONSTRAINT ck_eos_approval_line_entry_order CHECK (
        (line_type = 'APPROVAL' AND line_order BETWEEN 1 AND 4)
        OR (line_type IN ('CONSENT', 'REFERENCE') AND line_order BETWEEN 1 AND 5)
    ),
    CONSTRAINT ck_eos_approval_line_entry_execution CHECK (
        (line_type IN ('APPROVAL', 'CONSENT') AND execution_order BETWEEN 1 AND 9)
        OR (line_type = 'REFERENCE' AND execution_order IS NULL)
    ),
    CONSTRAINT ck_eos_approval_line_entry_routing CHECK (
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
                    AND authority_role IS NULL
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
    ),
    CONSTRAINT ck_eos_approval_line_entry_manual_reason CHECK (
        (manually_changed = FALSE AND manual_change_reason IS NULL)
        OR (
            manually_changed = TRUE
            AND manual_change_reason IS NOT NULL
            AND char_length(manual_change_reason) BETWEEN 1 AND 1000
        )
    ),
    CONSTRAINT ck_eos_approval_line_entry_hash CHECK (
        authority_hash ~ '^sha256:[0-9a-f]{64}$'
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_eos_approval_line_entry_execution
    ON eos_approval_line_entry (
        tenant_id, line_revision_id, execution_order
    )
    WHERE execution_order IS NOT NULL;

CREATE INDEX IF NOT EXISTS ix_eos_approval_line_revision_document
    ON eos_approval_line_revision (
        tenant_id, document_kind, document_id, document_revision
    );

CREATE OR REPLACE FUNCTION eos_guard_approval_line_revision_immutable()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Approval line revisions are immutable'
        USING ERRCODE = '55000';
END;
$$;

DROP TRIGGER IF EXISTS trg_eos_approval_line_revision_immutable
    ON eos_approval_line_revision;
CREATE TRIGGER trg_eos_approval_line_revision_immutable
BEFORE UPDATE OR DELETE ON eos_approval_line_revision
FOR EACH ROW EXECUTE FUNCTION eos_guard_approval_line_revision_immutable();

CREATE OR REPLACE FUNCTION eos_guard_approval_line_entry_immutable()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Approval line entries are immutable'
        USING ERRCODE = '55000';
END;
$$;

DROP TRIGGER IF EXISTS trg_eos_approval_line_entry_immutable
    ON eos_approval_line_entry;
CREATE TRIGGER trg_eos_approval_line_entry_immutable
BEFORE UPDATE OR DELETE ON eos_approval_line_entry
FOR EACH ROW EXECUTE FUNCTION eos_guard_approval_line_entry_immutable();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2575_eos_approval_line_revision',
    'Immutable document approval, consent, and reference line revisions'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
