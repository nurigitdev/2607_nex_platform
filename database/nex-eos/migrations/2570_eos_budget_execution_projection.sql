BEGIN;

ALTER TABLE eos_voucher_candidate_line
    ADD COLUMN IF NOT EXISTS budget_commitment_id UUID;

ALTER TABLE eos_voucher_candidate_line
    ADD CONSTRAINT fk_eos_candidate_line_budget_commitment
    FOREIGN KEY (tenant_id, budget_commitment_id)
    REFERENCES eos_budget_commitment (tenant_id, commitment_id)
    ON DELETE RESTRICT;

CREATE INDEX IF NOT EXISTS ix_eos_candidate_line_budget_commitment
    ON eos_voucher_candidate_line (tenant_id, budget_commitment_id)
    WHERE budget_commitment_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS eos_budget_journal_consumption (
    tenant_id VARCHAR(128) NOT NULL,
    company_id UUID NOT NULL,
    consumption_id UUID NOT NULL,
    commitment_id UUID NOT NULL,
    journal_id UUID NOT NULL,
    journal_line_no INTEGER NOT NULL,
    candidate_id UUID NOT NULL,
    candidate_revision INTEGER NOT NULL,
    consumed_amount NUMERIC(20, 4) NOT NULL,
    currency CHAR(3) NOT NULL,
    consumption_hash VARCHAR(71) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (tenant_id, consumption_id),
    CONSTRAINT ux_eos_budget_journal_consumption UNIQUE (
        tenant_id, commitment_id, journal_id, journal_line_no
    ),
    CONSTRAINT fk_eos_budget_journal_consumption_commitment FOREIGN KEY (
        tenant_id, commitment_id
    ) REFERENCES eos_budget_commitment (
        tenant_id, commitment_id
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_journal_consumption_journal FOREIGN KEY (
        tenant_id, company_id, journal_id
    ) REFERENCES eos_journal_header (
        tenant_id, company_id, journal_id
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_journal_consumption_candidate FOREIGN KEY (
        tenant_id, candidate_id, candidate_revision
    ) REFERENCES eos_voucher_candidate_revision (
        tenant_id, candidate_id, revision_no
    ) ON DELETE RESTRICT,
    CONSTRAINT ck_eos_budget_journal_consumption_amount CHECK (
        consumed_amount > 0
    ),
    CONSTRAINT ck_eos_budget_journal_consumption_line CHECK (
        journal_line_no > 0 AND candidate_revision > 0
    ),
    CONSTRAINT ck_eos_budget_journal_consumption_currency CHECK (
        currency ~ '^[A-Z]{3}$'
    ),
    CONSTRAINT ck_eos_budget_journal_consumption_hash CHECK (
        consumption_hash ~ '^sha256:[0-9a-f]{64}$'
    )
);

CREATE INDEX IF NOT EXISTS ix_eos_budget_journal_consumption_journal
    ON eos_budget_journal_consumption (
        tenant_id, company_id, journal_id, journal_line_no
    );

CREATE TABLE IF NOT EXISTS eos_budget_execution_projection (
    tenant_id VARCHAR(128) NOT NULL,
    company_id UUID NOT NULL,
    projection_id UUID NOT NULL,
    budget_book_id UUID NOT NULL,
    book_version INTEGER NOT NULL,
    budget_id UUID NOT NULL,
    budget_version INTEGER NOT NULL,
    binding_id UUID NOT NULL,
    binding_version INTEGER NOT NULL,
    mother_project_id UUID NOT NULL,
    project_id UUID NOT NULL,
    project_code VARCHAR(11) NOT NULL,
    account_id UUID NOT NULL,
    account_code VARCHAR(64) NOT NULL,
    currency CHAR(3) NOT NULL,
    partition_kind VARCHAR(16) NOT NULL,
    approved_amount NUMERIC(20, 4) NOT NULL,
    reserved_amount NUMERIC(20, 4) NOT NULL,
    committed_amount NUMERIC(20, 4) NOT NULL,
    posted_amount NUMERIC(20, 4) NOT NULL,
    available_amount NUMERIC(20, 4) NOT NULL,
    authority_hash VARCHAR(71) NOT NULL,
    watermark_hash VARCHAR(71) NOT NULL,
    rebuilt_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (tenant_id, company_id, projection_id),
    CONSTRAINT ux_eos_budget_execution_binding UNIQUE (
        tenant_id, company_id, binding_id, binding_version
    ),
    CONSTRAINT fk_eos_budget_execution_book FOREIGN KEY (
        tenant_id, company_id, budget_book_id, book_version
    ) REFERENCES eos_budget_book (
        tenant_id, company_id, budget_book_id, book_version
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_execution_budget FOREIGN KEY (
        tenant_id, company_id, budget_id, budget_version
    ) REFERENCES eos_budget (
        tenant_id, company_id, budget_id, budget_version
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_execution_binding FOREIGN KEY (
        tenant_id, company_id, project_id, binding_id, binding_version
    ) REFERENCES eos_project_budget_binding (
        tenant_id, company_id, project_id, binding_id, binding_version
    ) ON DELETE RESTRICT,
    CONSTRAINT ck_eos_budget_execution_partition CHECK (
        partition_kind IN ('MOTHER_DIRECT', 'CHILD_PROJECT')
    ),
    CONSTRAINT ck_eos_budget_execution_versions CHECK (
        book_version > 0 AND budget_version > 0 AND binding_version > 0
    ),
    CONSTRAINT ck_eos_budget_execution_amounts CHECK (
        approved_amount >= 0 AND reserved_amount >= 0
        AND committed_amount >= 0 AND posted_amount >= 0
        AND available_amount = approved_amount - reserved_amount
            - committed_amount - posted_amount
    ),
    CONSTRAINT ck_eos_budget_execution_currency CHECK (
        currency ~ '^[A-Z]{3}$'
    ),
    CONSTRAINT ck_eos_budget_execution_hashes CHECK (
        authority_hash ~ '^sha256:[0-9a-f]{64}$'
        AND watermark_hash ~ '^sha256:[0-9a-f]{64}$'
    )
);

CREATE INDEX IF NOT EXISTS ix_eos_budget_execution_lookup
    ON eos_budget_execution_projection (
        tenant_id, company_id, budget_book_id, account_code, project_code
    );

CREATE OR REPLACE FUNCTION eos_guard_budget_journal_consumption()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Budget Journal consumption is append-only'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER trg_eos_budget_journal_consumption_immutable
BEFORE UPDATE OR DELETE ON eos_budget_journal_consumption
FOR EACH ROW EXECUTE FUNCTION eos_guard_budget_journal_consumption();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2570_eos_budget_execution_projection',
    'Voucher commitment binding, atomic Journal consumption, and rebuildable Budget execution projection'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
