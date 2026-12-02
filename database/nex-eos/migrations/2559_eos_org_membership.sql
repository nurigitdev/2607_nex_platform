BEGIN;

CREATE TABLE IF NOT EXISTS eos_org_membership (
    tenant_id VARCHAR(128) NOT NULL,
    org_membership_id UUID NOT NULL,
    org_unit_id UUID NOT NULL,
    principal_ref_type VARCHAR(32) NOT NULL,
    principal_id VARCHAR(128) NOT NULL,
    membership_kind VARCHAR(16) NOT NULL,
    status VARCHAR(16) NOT NULL,
    effective_from TIMESTAMPTZ NOT NULL,
    effective_until TIMESTAMPTZ,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_org_membership
        PRIMARY KEY (tenant_id, org_membership_id),
    CONSTRAINT fk_eos_org_membership_unit
        FOREIGN KEY (tenant_id, org_unit_id)
        REFERENCES eos_org_unit (tenant_id, org_unit_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_eos_org_membership_ref_type
        CHECK (principal_ref_type = 'oa.user'),
    CONSTRAINT ck_eos_org_membership_principal
        CHECK (principal_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
    CONSTRAINT ck_eos_org_membership_kind
        CHECK (membership_kind IN ('PRIMARY', 'SECONDARY')),
    CONSTRAINT ck_eos_org_membership_status
        CHECK (status IN ('ACTIVE', 'INACTIVE')),
    CONSTRAINT ck_eos_org_membership_period
        CHECK (effective_until IS NULL OR effective_until > effective_from),
    CONSTRAINT ck_eos_org_membership_version CHECK (version > 0)
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_eos_org_membership_primary
    ON eos_org_membership (tenant_id, principal_ref_type, principal_id)
    WHERE status = 'ACTIVE' AND membership_kind = 'PRIMARY';

CREATE UNIQUE INDEX IF NOT EXISTS ux_eos_org_membership_active
    ON eos_org_membership (
        tenant_id,
        org_unit_id,
        principal_ref_type,
        principal_id,
        membership_kind
    )
    WHERE status = 'ACTIVE';

CREATE INDEX IF NOT EXISTS ix_eos_org_membership_unit
    ON eos_org_membership (tenant_id, org_unit_id, status);

INSERT INTO schema_migrations (version, description)
VALUES (
    '2559_eos_org_membership',
    'Tenant organization membership and effective assignment boundary'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
