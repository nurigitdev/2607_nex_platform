BEGIN;

CREATE TABLE IF NOT EXISTS eos_tenant_business_foundation (
    tenant_id VARCHAR(128) NOT NULL,
    foundation_id UUID NOT NULL,
    company_id UUID NOT NULL,
    profile_id VARCHAR(128) NOT NULL,
    profile_version INTEGER NOT NULL,
    profile_digest VARCHAR(71) NOT NULL,
    request_hash VARCHAR(71) NOT NULL,
    state VARCHAR(32) NOT NULL,
    last_completed_step VARCHAR(64),
    version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_tenant_business_foundation PRIMARY KEY (tenant_id, foundation_id),
    CONSTRAINT ux_eos_tenant_foundation_company UNIQUE (tenant_id, company_id),
    CONSTRAINT ck_eos_tenant_foundation_state
        CHECK (state IN ('PROVISIONING', 'PARTIAL', 'FOUNDATION_READY', 'FAILED')),
    CONSTRAINT ck_eos_tenant_foundation_version CHECK (version > 0)
);

CREATE TABLE IF NOT EXISTS eos_tenant_foundation_step (
    tenant_id VARCHAR(128) NOT NULL,
    foundation_id UUID NOT NULL,
    step_code VARCHAR(64) NOT NULL,
    step_hash VARCHAR(71) NOT NULL,
    resource_ref VARCHAR(256) NOT NULL,
    receipt_json JSONB NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_tenant_foundation_step
        PRIMARY KEY (tenant_id, foundation_id, step_code),
    CONSTRAINT fk_eos_tenant_foundation_step
        FOREIGN KEY (tenant_id, foundation_id)
        REFERENCES eos_tenant_business_foundation (tenant_id, foundation_id)
        ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS ix_eos_tenant_foundation_state
    ON eos_tenant_business_foundation (tenant_id, state, updated_at);

INSERT INTO schema_migrations (version, description)
VALUES (
    '2562_eos_tenant_business_foundation',
    'Restart-safe tenant business foundation profile and step receipts'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
