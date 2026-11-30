BEGIN;

CREATE TABLE IF NOT EXISTS eos_spend_execution (
    tenant_id VARCHAR(128) NOT NULL,
    execution_id UUID NOT NULL,
    company_id UUID NOT NULL,
    envelope_id UUID NOT NULL,
    spend_execution_no VARCHAR(24) NULL,
    recorder_subject_id VARCHAR(128) NOT NULL,
    state VARCHAR(24) NOT NULL,
    execution_date DATE NOT NULL,
    original_currency VARCHAR(3) NOT NULL,
    executed_amount NUMERIC(20, 4) NOT NULL,
    source_type VARCHAR(32) NOT NULL,
    source_ref VARCHAR(256) NULL,
    replay_key VARCHAR(256) NOT NULL,
    approved_document_hash VARCHAR(71) NOT NULL,
    project_set_hash VARCHAR(71) NOT NULL,
    semantic_hash VARCHAR(71) NOT NULL,
    authorization_hash VARCHAR(71) NULL,
    version INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    recorded_at TIMESTAMPTZ NULL,
    cancelled_at TIMESTAMPTZ NULL,
    PRIMARY KEY (tenant_id, execution_id),
    CONSTRAINT ux_eos_spend_replay
        UNIQUE (tenant_id, company_id, replay_key),
    CONSTRAINT fk_eos_spend_company
        FOREIGN KEY (tenant_id, company_id)
        REFERENCES eos_legal_entity (tenant_id, company_id),
    CONSTRAINT fk_eos_spend_envelope
        FOREIGN KEY (tenant_id, envelope_id)
        REFERENCES eos_approved_document_envelope (tenant_id, envelope_id),
    CONSTRAINT ck_eos_spend_state CHECK (
        state IN (
            'DRAFT', 'RECORDED', 'EVIDENCE_READY',
            'VOUCHER_LINKED', 'POSTED', 'CANCELLED'
        )
    ),
    CONSTRAINT ck_eos_spend_amount CHECK (executed_amount > 0),
    CONSTRAINT ck_eos_spend_number_shape CHECK (
        spend_execution_no IS NULL OR length(spend_execution_no) = 24
    ),
    CONSTRAINT ck_eos_spend_version CHECK (version > 0)
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_eos_spend_number
    ON eos_spend_execution (tenant_id, company_id, spend_execution_no)
    WHERE spend_execution_no IS NOT NULL;

CREATE INDEX IF NOT EXISTS ix_eos_spend_envelope_state
    ON eos_spend_execution (tenant_id, envelope_id, state);

CREATE TABLE IF NOT EXISTS eos_spend_allocation (
    tenant_id VARCHAR(128) NOT NULL,
    execution_id UUID NOT NULL,
    project_id UUID NOT NULL,
    project_code VARCHAR(11) NOT NULL,
    allocated_amount NUMERIC(20, 4) NOT NULL,
    allocation_hash VARCHAR(71) NOT NULL,
    PRIMARY KEY (tenant_id, execution_id, project_id),
    CONSTRAINT ux_eos_spend_allocation_code
        UNIQUE (tenant_id, execution_id, project_code),
    CONSTRAINT fk_eos_spend_allocation_execution
        FOREIGN KEY (tenant_id, execution_id)
        REFERENCES eos_spend_execution (tenant_id, execution_id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_eos_spend_allocation_project
        FOREIGN KEY (tenant_id, project_id)
        REFERENCES eos_project (tenant_id, project_id),
    CONSTRAINT ck_eos_spend_allocation_amount CHECK (allocated_amount > 0)
);

CREATE TABLE IF NOT EXISTS eos_spend_evidence (
    tenant_id VARCHAR(128) NOT NULL,
    evidence_id UUID NOT NULL,
    company_id UUID NOT NULL,
    execution_id UUID NOT NULL,
    evidence_type VARCHAR(24) NOT NULL,
    source_identity VARCHAR(256) NULL,
    external_document_no VARCHAR(256) NULL,
    issue_date DATE NULL,
    evidence_amount NUMERIC(20, 4) NULL,
    evidence_currency VARCHAR(3) NULL,
    object_ref VARCHAR(256) NOT NULL,
    storage_owner VARCHAR(128) NOT NULL,
    object_version_ref VARCHAR(128) NULL,
    display_name VARCHAR(512) NOT NULL,
    media_type VARCHAR(192) NOT NULL,
    size_bytes BIGINT NOT NULL,
    content_sha256 VARCHAR(64) NOT NULL,
    source_fingerprint VARCHAR(71) NOT NULL,
    evidence_hash VARCHAR(71) NOT NULL,
    created_by_subject_id VARCHAR(128) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (tenant_id, evidence_id),
    CONSTRAINT ux_eos_spend_evidence_fingerprint
        UNIQUE (tenant_id, company_id, source_fingerprint),
    CONSTRAINT ux_eos_spend_evidence_object
        UNIQUE (tenant_id, execution_id, object_ref),
    CONSTRAINT fk_eos_spend_evidence_execution
        FOREIGN KEY (tenant_id, execution_id)
        REFERENCES eos_spend_execution (tenant_id, execution_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_eos_spend_evidence_type CHECK (
        evidence_type IN (
            'RECEIPT', 'TAX_INVOICE', 'CARD_RECEIPT', 'CONTRACT', 'OTHER'
        )
    ),
    CONSTRAINT ck_eos_spend_evidence_size CHECK (size_bytes >= 0),
    CONSTRAINT ck_eos_spend_evidence_money CHECK (
        (evidence_amount IS NULL AND evidence_currency IS NULL)
        OR (evidence_amount > 0 AND evidence_currency IS NOT NULL)
    )
);

CREATE OR REPLACE FUNCTION eos_guard_spend_execution_identity()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
       OR NEW.execution_id IS DISTINCT FROM OLD.execution_id
       OR NEW.company_id IS DISTINCT FROM OLD.company_id
       OR NEW.envelope_id IS DISTINCT FROM OLD.envelope_id
       OR NEW.recorder_subject_id IS DISTINCT FROM OLD.recorder_subject_id
       OR NEW.execution_date IS DISTINCT FROM OLD.execution_date
       OR NEW.original_currency IS DISTINCT FROM OLD.original_currency
       OR NEW.executed_amount IS DISTINCT FROM OLD.executed_amount
       OR NEW.source_type IS DISTINCT FROM OLD.source_type
       OR NEW.source_ref IS DISTINCT FROM OLD.source_ref
       OR NEW.replay_key IS DISTINCT FROM OLD.replay_key
       OR NEW.approved_document_hash IS DISTINCT FROM OLD.approved_document_hash
       OR NEW.project_set_hash IS DISTINCT FROM OLD.project_set_hash
       OR NEW.semantic_hash IS DISTINCT FROM OLD.semantic_hash
       OR (
            OLD.spend_execution_no IS NOT NULL
            AND NEW.spend_execution_no IS DISTINCT FROM OLD.spend_execution_no
       ) THEN
        RAISE EXCEPTION 'Spend execution identity is immutable'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_eos_spend_execution_identity
BEFORE UPDATE ON eos_spend_execution
FOR EACH ROW EXECUTE FUNCTION eos_guard_spend_execution_identity();

CREATE OR REPLACE FUNCTION eos_guard_spend_append_only()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Spend execution child facts are append-only'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER trg_eos_spend_allocation_append_only
BEFORE UPDATE OR DELETE ON eos_spend_allocation
FOR EACH ROW EXECUTE FUNCTION eos_guard_spend_append_only();

CREATE TRIGGER trg_eos_spend_evidence_append_only
BEFORE UPDATE OR DELETE ON eos_spend_evidence
FOR EACH ROW EXECUTE FUNCTION eos_guard_spend_append_only();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2557_eos_spend_execution_evidence',
    'Project-scoped SpendExecution allowance reservation and evidence lineage'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
