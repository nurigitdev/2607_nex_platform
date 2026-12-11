BEGIN;

CREATE TABLE IF NOT EXISTS eos_budget_book (
    tenant_id VARCHAR(128) NOT NULL,
    company_id UUID NOT NULL,
    budget_book_id UUID NOT NULL,
    book_version INTEGER NOT NULL,
    fiscal_year INTEGER NOT NULL,
    mother_project_id UUID NOT NULL,
    mother_project_code VARCHAR(11) NOT NULL,
    posting_policy VARCHAR(24) NOT NULL,
    effective_from DATE NOT NULL,
    effective_until DATE,
    approved_by VARCHAR(128) NOT NULL,
    approved_proof VARCHAR(256) NOT NULL,
    source_ref VARCHAR(256) NOT NULL,
    source_hash VARCHAR(71) NOT NULL,
    book_hash VARCHAR(71) NOT NULL,
    state VARCHAR(16) NOT NULL,
    business_operation_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (
        tenant_id, company_id, budget_book_id, book_version
    ),
    CONSTRAINT ux_eos_budget_book_year_version UNIQUE (
        tenant_id, company_id, fiscal_year, book_version
    ),
    CONSTRAINT ux_eos_budget_book_hash UNIQUE (
        tenant_id, company_id, book_hash
    ),
    CONSTRAINT ux_eos_budget_book_operation UNIQUE (
        tenant_id, business_operation_id
    ),
    CONSTRAINT fk_eos_budget_book_company FOREIGN KEY (
        tenant_id, company_id
    ) REFERENCES eos_legal_entity (
        tenant_id, company_id
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_book_mother FOREIGN KEY (
        tenant_id, mother_project_id
    ) REFERENCES eos_project (
        tenant_id, project_id
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_book_operation FOREIGN KEY (
        tenant_id, business_operation_id
    ) REFERENCES eos_business_operation (
        tenant_id, business_operation_id
    ) ON DELETE RESTRICT,
    CONSTRAINT ck_eos_budget_book_version CHECK (book_version > 0),
    CONSTRAINT ck_eos_budget_book_year CHECK (
        fiscal_year BETWEEN 2000 AND 9999
    ),
    CONSTRAINT ck_eos_budget_book_mother_code CHECK (
        mother_project_code ~ '^[A-Z0-9]{4}[DMSOIG][0-9]{6}$'
    ),
    CONSTRAINT ck_eos_budget_book_policy CHECK (
        posting_policy IN ('CHILD_ONLY', 'MOTHER_AND_CHILD')
    ),
    CONSTRAINT ck_eos_budget_book_period CHECK (
        effective_until IS NULL OR effective_until >= effective_from
    ),
    CONSTRAINT ck_eos_budget_book_hashes CHECK (
        source_hash ~ '^sha256:[0-9a-f]{64}$'
        AND book_hash ~ '^sha256:[0-9a-f]{64}$'
    ),
    CONSTRAINT ck_eos_budget_book_state CHECK (
        state IN ('ACTIVE', 'CLOSING', 'CLOSED')
    )
);

CREATE INDEX IF NOT EXISTS ix_eos_budget_book_current
    ON eos_budget_book (
        tenant_id, company_id, fiscal_year,
        effective_from, book_version DESC
    );

CREATE INDEX IF NOT EXISTS ix_eos_budget_book_mother
    ON eos_budget_book (
        tenant_id, mother_project_id, fiscal_year, book_version DESC
    );

INSERT INTO schema_migrations (version, description)
VALUES (
    '2567_eos_annual_budget_book',
    'Annual Budget Book and approved Mother Project posting-policy revisions'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
