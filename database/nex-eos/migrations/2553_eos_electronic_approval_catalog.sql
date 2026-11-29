BEGIN;

CREATE TABLE IF NOT EXISTS eos_ea_doc_definition (
    tenant_id VARCHAR(128) NOT NULL,
    definition_id UUID NOT NULL,
    document_type_code VARCHAR(192) NOT NULL,
    catalog_version VARCHAR(64) NOT NULL,
    definition_version INTEGER NOT NULL,
    display_name_ko VARCHAR(120) NOT NULL,
    aggregate_class VARCHAR(32) NOT NULL,
    domain_owner VARCHAR(64) NOT NULL,
    amount_policy VARCHAR(24) NOT NULL,
    project_policy VARCHAR(16) NOT NULL,
    privacy_classification VARCHAR(32) NOT NULL,
    current_contract VARCHAR(64) NOT NULL,
    template_definition JSONB NOT NULL,
    template_digest VARCHAR(71) NOT NULL,
    renderer_compatibility_version INTEGER NOT NULL,
    handler_key VARCHAR(192) NULL,
    oa_action VARCHAR(192) NULL,
    approval_policy_ref VARCHAR(192) NULL,
    aliases JSONB NOT NULL,
    definition_digest VARCHAR(71) NOT NULL,
    created_by_subject_id VARCHAR(128) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_ea_doc_definition PRIMARY KEY (
        tenant_id, definition_id
    ),
    CONSTRAINT ux_eos_ea_doc_definition_version UNIQUE (
        tenant_id, document_type_code, definition_version
    ),
    CONSTRAINT ck_eos_ea_doc_definition_version CHECK (
        definition_version > 0 AND renderer_compatibility_version > 0
    ),
    CONSTRAINT ck_eos_ea_doc_definition_aggregate CHECK (
        aggregate_class IN (
            'AMOUNT_PROPOSAL', 'PROJECT_APPLICATION',
            'NON_FINANCIAL_APPROVAL', 'DOMAIN_REPORT'
        )
    ),
    CONSTRAINT ck_eos_ea_doc_definition_amount CHECK (
        amount_policy IN ('REQUIRED', 'OPTIONAL_METADATA', 'FORBIDDEN')
    ),
    CONSTRAINT ck_eos_ea_doc_definition_project CHECK (
        project_policy IN ('REQUIRED', 'OPTIONAL', 'FORBIDDEN')
    ),
    CONSTRAINT ck_eos_ea_doc_definition_template CHECK (
        jsonb_typeof(template_definition) = 'object'
        AND jsonb_typeof(aliases) = 'array'
        AND template_digest ~ '^sha256:[0-9a-f]{64}$'
        AND definition_digest ~ '^sha256:[0-9a-f]{64}$'
    )
);

CREATE INDEX IF NOT EXISTS ix_eos_ea_doc_definition_lookup
    ON eos_ea_doc_definition (
        tenant_id, document_type_code, definition_version DESC
    );

CREATE TABLE IF NOT EXISTS eos_ea_doc_activation (
    tenant_id VARCHAR(128) NOT NULL,
    definition_id UUID NOT NULL,
    document_type_code VARCHAR(192) NOT NULL,
    state VARCHAR(24) NOT NULL,
    activation_blockers JSONB NOT NULL,
    effective_from TIMESTAMPTZ NULL,
    effective_until TIMESTAMPTZ NULL,
    version INTEGER NOT NULL,
    updated_by_subject_id VARCHAR(128) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_ea_doc_activation PRIMARY KEY (
        tenant_id, definition_id
    ),
    CONSTRAINT fk_eos_ea_doc_activation_definition FOREIGN KEY (
        tenant_id, definition_id
    ) REFERENCES eos_ea_doc_definition (tenant_id, definition_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_eos_ea_doc_activation_state CHECK (
        state IN (
            'DESIGN_CANDIDATE', 'REVIEWED', 'ADMITTED_INACTIVE',
            'ACTIVE', 'RETIRED'
        )
    ),
    CONSTRAINT ck_eos_ea_doc_activation_values CHECK (
        jsonb_typeof(activation_blockers) = 'array'
        AND version > 0
        AND (effective_until IS NULL OR effective_from IS NOT NULL)
        AND (
            effective_until IS NULL OR effective_until > effective_from
        )
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_eos_ea_doc_one_active_version
    ON eos_ea_doc_activation (tenant_id, document_type_code)
    WHERE state = 'ACTIVE';

CREATE INDEX IF NOT EXISTS ix_eos_ea_doc_activation_lookup
    ON eos_ea_doc_activation (
        tenant_id, state, document_type_code, effective_from, effective_until
    );

CREATE OR REPLACE FUNCTION eos_reject_ea_doc_definition_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Electronic approval definitions are immutable'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER trg_eos_ea_doc_definition_immutable
BEFORE UPDATE OR DELETE ON eos_ea_doc_definition
FOR EACH ROW EXECUTE FUNCTION eos_reject_ea_doc_definition_mutation();

CREATE OR REPLACE FUNCTION eos_guard_ea_doc_activation_identity()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Electronic approval activation history cannot be deleted'
            USING ERRCODE = '55000';
    END IF;
    IF ROW(NEW.tenant_id, NEW.definition_id, NEW.document_type_code,
           NEW.created_at)
       IS DISTINCT FROM
       ROW(OLD.tenant_id, OLD.definition_id, OLD.document_type_code,
           OLD.created_at) THEN
        RAISE EXCEPTION 'Electronic approval activation identity is immutable'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_eos_ea_doc_activation_identity
BEFORE UPDATE OR DELETE ON eos_ea_doc_activation
FOR EACH ROW EXECUTE FUNCTION eos_guard_ea_doc_activation_identity();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2553_eos_electronic_approval_catalog',
    'Versioned electronic approval catalog definitions and activation policy'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
