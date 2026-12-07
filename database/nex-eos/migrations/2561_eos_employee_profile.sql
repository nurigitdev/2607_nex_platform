BEGIN;

CREATE TABLE IF NOT EXISTS eos_employee_profile (
    tenant_id VARCHAR(128) NOT NULL,
    subject_id VARCHAR(128) NOT NULL,
    employee_id VARCHAR(64) NOT NULL,
    display_name VARCHAR(200) NOT NULL,
    org_unit_id UUID NOT NULL,
    position_name VARCHAR(120) NOT NULL,
    work_responsibility VARCHAR(200),
    email VARCHAR(254) NOT NULL,
    phone VARCHAR(32) NOT NULL,
    status VARCHAR(16) NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_employee_profile
        PRIMARY KEY (tenant_id, subject_id),
    CONSTRAINT ux_eos_employee_profile_employee
        UNIQUE (tenant_id, employee_id),
    CONSTRAINT fk_eos_employee_profile_org
        FOREIGN KEY (tenant_id, org_unit_id)
        REFERENCES eos_org_unit (tenant_id, org_unit_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_eos_employee_profile_status
        CHECK (status IN ('ACTIVE', 'SUSPENDED')),
    CONSTRAINT ck_eos_employee_profile_version CHECK (version > 0)
);

CREATE INDEX IF NOT EXISTS ix_eos_employee_profile_org
    ON eos_employee_profile (tenant_id, org_unit_id, status, employee_id);

COMMENT ON TABLE eos_employee_profile IS
    'Tenant-scoped employee business profile; OA remains identity and authorization SoR';

INSERT INTO schema_migrations (version, description)
VALUES (
    '2561_eos_employee_profile',
    'Tenant employee directory business-profile and contact ownership'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
