BEGIN;

CREATE TABLE IF NOT EXISTS eos_number_tenant (
    tenant_id VARCHAR(128) PRIMARY KEY,
    tenant_code VARCHAR(4) NOT NULL,
    profile_hash VARCHAR(71) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT ux_eos_number_tenant_code UNIQUE (tenant_code),
    CONSTRAINT ck_eos_number_tenant_code CHECK (length(tenant_code) = 4)
);

CREATE TABLE IF NOT EXISTS eos_number_entity (
    tenant_id VARCHAR(128) NOT NULL,
    company_id UUID NOT NULL,
    entity_code VARCHAR(4) NOT NULL,
    business_timezone VARCHAR(64) NOT NULL,
    profile_hash VARCHAR(71) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_number_entity PRIMARY KEY (tenant_id, company_id),
    CONSTRAINT ux_eos_number_entity_code UNIQUE (tenant_id, entity_code),
    CONSTRAINT fk_eos_number_entity_tenant FOREIGN KEY (tenant_id)
        REFERENCES eos_number_tenant (tenant_id) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_number_entity_company FOREIGN KEY (tenant_id, company_id)
        REFERENCES eos_legal_entity (tenant_id, company_id) ON DELETE RESTRICT,
    CONSTRAINT ck_eos_number_entity_code CHECK (length(entity_code) = 4)
);

CREATE TABLE IF NOT EXISTS eos_number_counter (
    tenant_id VARCHAR(128) NOT NULL,
    company_id UUID NOT NULL,
    number_kind VARCHAR(32) NOT NULL,
    counter_year INTEGER NOT NULL,
    last_serial BIGINT NOT NULL,
    version INTEGER NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_number_counter PRIMARY KEY (
        tenant_id, company_id, number_kind, counter_year
    ),
    CONSTRAINT fk_eos_number_counter_entity FOREIGN KEY (tenant_id, company_id)
        REFERENCES eos_number_entity (tenant_id, company_id) ON DELETE RESTRICT,
    CONSTRAINT ck_eos_number_counter_kind CHECK (
        number_kind IN (
            'BUSINESS_PROPOSAL', 'SPEND_EXECUTION',
            'VOUCHER_CANDIDATE', 'POSTED_JOURNAL'
        )
    ),
    CONSTRAINT ck_eos_number_counter_year CHECK (
        counter_year BETWEEN 2000 AND 9999
    ),
    CONSTRAINT ck_eos_number_counter_serial CHECK (
        last_serial BETWEEN 1 AND 999999
    ),
    CONSTRAINT ck_eos_number_counter_version CHECK (version > 0)
);

CREATE TABLE IF NOT EXISTS eos_number_issue (
    tenant_id VARCHAR(128) NOT NULL,
    company_id UUID NOT NULL,
    number_kind VARCHAR(32) NOT NULL,
    issuance_key VARCHAR(256) NOT NULL,
    semantic_hash VARCHAR(71) NOT NULL,
    counter_year INTEGER NOT NULL,
    serial BIGINT NOT NULL,
    business_number VARCHAR(24) NOT NULL,
    issued_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_number_issue PRIMARY KEY (
        tenant_id, company_id, number_kind, issuance_key
    ),
    CONSTRAINT ux_eos_number_issue_number UNIQUE (
        tenant_id, company_id, business_number
    ),
    CONSTRAINT ux_eos_number_issue_serial UNIQUE (
        tenant_id, company_id, number_kind, counter_year, serial
    ),
    CONSTRAINT fk_eos_number_issue_counter FOREIGN KEY (
        tenant_id, company_id, number_kind, counter_year
    ) REFERENCES eos_number_counter (
        tenant_id, company_id, number_kind, counter_year
    ) ON DELETE RESTRICT,
    CONSTRAINT ck_eos_number_issue_kind CHECK (
        number_kind IN (
            'BUSINESS_PROPOSAL', 'SPEND_EXECUTION',
            'VOUCHER_CANDIDATE', 'POSTED_JOURNAL'
        )
    ),
    CONSTRAINT ck_eos_number_issue_year CHECK (
        counter_year BETWEEN 2000 AND 9999
    ),
    CONSTRAINT ck_eos_number_issue_serial CHECK (
        serial BETWEEN 1 AND 999999
    ),
    CONSTRAINT ck_eos_number_issue_shape CHECK (length(business_number) = 24)
);

CREATE OR REPLACE FUNCTION eos_reject_number_profile_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Business numbering profiles are immutable'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER trg_eos_number_tenant_immutable
BEFORE UPDATE OR DELETE ON eos_number_tenant
FOR EACH ROW EXECUTE FUNCTION eos_reject_number_profile_mutation();

CREATE TRIGGER trg_eos_number_entity_immutable
BEFORE UPDATE OR DELETE ON eos_number_entity
FOR EACH ROW EXECUTE FUNCTION eos_reject_number_profile_mutation();

CREATE OR REPLACE FUNCTION eos_reject_number_issue_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Issued business numbers are immutable'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER trg_eos_number_issue_immutable
BEFORE UPDATE OR DELETE ON eos_number_issue
FOR EACH ROW EXECUTE FUNCTION eos_reject_number_issue_mutation();

CREATE OR REPLACE FUNCTION eos_reject_number_counter_delete()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Business number counters cannot be deleted'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER trg_eos_number_counter_no_delete
BEFORE DELETE ON eos_number_counter
FOR EACH ROW EXECUTE FUNCTION eos_reject_number_counter_delete();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2555_eos_business_number_foundation',
    'Project-scoped business number profiles, counters, and immutable issue ledger'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
