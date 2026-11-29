BEGIN;

CREATE TABLE IF NOT EXISTS eos_ea_document (
    tenant_id VARCHAR(128) NOT NULL,
    document_id UUID NOT NULL,
    definition_id UUID NOT NULL,
    document_type_code VARCHAR(192) NOT NULL,
    company_id UUID NOT NULL,
    owner_subject_id VARCHAR(128) NOT NULL,
    state VARCHAR(16) NOT NULL,
    current_revision_no INTEGER NOT NULL,
    version INTEGER NOT NULL,
    submitted_revision_no INTEGER NULL,
    submitted_content_hash VARCHAR(71) NULL,
    approval_case_id UUID NULL,
    approval_line_hash VARCHAR(71) NULL,
    approval_receipt_hash VARCHAR(71) NULL,
    decided_by_subject_id VARCHAR(128) NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    submitted_at TIMESTAMPTZ NULL,
    decided_at TIMESTAMPTZ NULL,
    cancelled_at TIMESTAMPTZ NULL,
    CONSTRAINT pk_eos_ea_document PRIMARY KEY (tenant_id, document_id),
    CONSTRAINT fk_eos_ea_document_definition FOREIGN KEY (
        tenant_id, definition_id
    ) REFERENCES eos_ea_doc_definition (tenant_id, definition_id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_eos_ea_document_company FOREIGN KEY (
        tenant_id, company_id
    ) REFERENCES eos_legal_entity (tenant_id, company_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_eos_ea_document_state CHECK (
        state IN ('DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED', 'CANCELLED')
    ),
    CONSTRAINT ck_eos_ea_document_versions CHECK (
        current_revision_no > 0 AND version > 0
    ),
    CONSTRAINT ck_eos_ea_document_hashes CHECK (
        (submitted_content_hash IS NULL OR submitted_content_hash ~ '^sha256:[0-9a-f]{64}$')
        AND (approval_line_hash IS NULL OR approval_line_hash ~ '^sha256:[0-9a-f]{64}$')
        AND (approval_receipt_hash IS NULL OR approval_receipt_hash ~ '^sha256:[0-9a-f]{64}$')
    )
);

CREATE INDEX IF NOT EXISTS ix_eos_ea_document_owner
    ON eos_ea_document (
        tenant_id, owner_subject_id, state, updated_at DESC
    );

CREATE TABLE IF NOT EXISTS eos_ea_document_revision (
    tenant_id VARCHAR(128) NOT NULL,
    document_id UUID NOT NULL,
    revision_no INTEGER NOT NULL,
    revision_id UUID NOT NULL,
    predecessor_revision_no INTEGER NULL,
    definition_id UUID NOT NULL,
    definition_digest VARCHAR(71) NOT NULL,
    template_digest VARCHAR(71) NOT NULL,
    title VARCHAR(300) NOT NULL,
    project_code VARCHAR(32) NULL,
    payload JSONB NOT NULL,
    payload_hash VARCHAR(71) NOT NULL,
    attachment_manifest JSONB NOT NULL,
    attachment_manifest_hash VARCHAR(71) NOT NULL,
    content_hash VARCHAR(71) NOT NULL,
    created_by_subject_id VARCHAR(128) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_ea_document_revision PRIMARY KEY (
        tenant_id, document_id, revision_no
    ),
    CONSTRAINT ux_eos_ea_document_revision_id UNIQUE (
        tenant_id, revision_id
    ),
    CONSTRAINT ux_eos_ea_document_content UNIQUE (
        tenant_id, document_id, content_hash
    ),
    CONSTRAINT fk_eos_ea_document_revision FOREIGN KEY (
        tenant_id, document_id
    ) REFERENCES eos_ea_document (tenant_id, document_id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_eos_ea_document_revision_definition FOREIGN KEY (
        tenant_id, definition_id
    ) REFERENCES eos_ea_doc_definition (tenant_id, definition_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_eos_ea_document_revision_number CHECK (
        revision_no > 0
        AND (predecessor_revision_no IS NULL OR predecessor_revision_no > 0)
    ),
    CONSTRAINT ck_eos_ea_document_revision_project CHECK (
        project_code IS NULL
        OR project_code ~ '^[A-Z0-9]{4}[DMSOIG][0-9]{6}$'
    ),
    CONSTRAINT ck_eos_ea_document_revision_payload CHECK (
        jsonb_typeof(payload) = 'object'
        AND jsonb_typeof(attachment_manifest) = 'array'
        AND definition_digest ~ '^sha256:[0-9a-f]{64}$'
        AND template_digest ~ '^sha256:[0-9a-f]{64}$'
        AND payload_hash ~ '^sha256:[0-9a-f]{64}$'
        AND attachment_manifest_hash ~ '^sha256:[0-9a-f]{64}$'
        AND content_hash ~ '^sha256:[0-9a-f]{64}$'
    )
);

CREATE OR REPLACE FUNCTION eos_reject_ea_document_revision_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Electronic approval document revisions are immutable'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER trg_eos_ea_document_revision_immutable
BEFORE UPDATE OR DELETE ON eos_ea_document_revision
FOR EACH ROW EXECUTE FUNCTION eos_reject_ea_document_revision_mutation();

CREATE OR REPLACE FUNCTION eos_guard_ea_document_identity()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Electronic approval document cannot be deleted'
            USING ERRCODE = '55000';
    END IF;
    IF ROW(NEW.tenant_id, NEW.document_id, NEW.definition_id,
           NEW.document_type_code, NEW.company_id, NEW.owner_subject_id,
           NEW.created_at)
       IS DISTINCT FROM
       ROW(OLD.tenant_id, OLD.document_id, OLD.definition_id,
           OLD.document_type_code, OLD.company_id, OLD.owner_subject_id,
           OLD.created_at) THEN
        RAISE EXCEPTION 'Electronic approval document identity is immutable'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_eos_ea_document_identity
BEFORE UPDATE OR DELETE ON eos_ea_document
FOR EACH ROW EXECUTE FUNCTION eos_guard_ea_document_identity();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2554_eos_electronic_approval_document',
    'Non-financial electronic approval document and immutable revision storage'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
