BEGIN;

CREATE TABLE IF NOT EXISTS eos_budget_commitment (
    tenant_id VARCHAR(128) NOT NULL,
    commitment_id UUID NOT NULL,
    company_id UUID NOT NULL,
    budget_book_id UUID NOT NULL,
    book_version INTEGER NOT NULL,
    budget_id UUID NOT NULL,
    budget_version INTEGER NOT NULL,
    binding_id UUID NOT NULL,
    binding_version INTEGER NOT NULL,
    project_id UUID NOT NULL,
    project_code VARCHAR(11) NOT NULL,
    account_id UUID NOT NULL,
    account_code VARCHAR(64) NOT NULL,
    currency CHAR(3) NOT NULL,
    authorized_amount NUMERIC(20, 4) NOT NULL,
    consumed_amount NUMERIC(20, 4) NOT NULL,
    state VARCHAR(16) NOT NULL,
    source_kind VARCHAR(64) NOT NULL,
    source_ref VARCHAR(256) NOT NULL,
    source_hash VARCHAR(71) NOT NULL,
    semantic_hash VARCHAR(71) NOT NULL,
    authorization_revision_hash VARCHAR(128) NOT NULL,
    expires_at TIMESTAMPTZ,
    version INTEGER NOT NULL,
    business_operation_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    committed_at TIMESTAMPTZ,
    released_at TIMESTAMPTZ,
    expired_at TIMESTAMPTZ,
    consumed_at TIMESTAMPTZ,
    PRIMARY KEY (tenant_id, commitment_id),
    CONSTRAINT ux_eos_budget_commitment_source UNIQUE (
        tenant_id, company_id, source_kind, source_ref
    ),
    CONSTRAINT fk_eos_budget_commitment_company FOREIGN KEY (
        tenant_id, company_id
    ) REFERENCES eos_legal_entity (
        tenant_id, company_id
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_commitment_book FOREIGN KEY (
        tenant_id, company_id, budget_book_id, book_version
    ) REFERENCES eos_budget_book (
        tenant_id, company_id, budget_book_id, book_version
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_commitment_budget FOREIGN KEY (
        tenant_id, company_id, budget_id, budget_version
    ) REFERENCES eos_budget (
        tenant_id, company_id, budget_id, budget_version
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_commitment_binding FOREIGN KEY (
        tenant_id, company_id, project_id, binding_id, binding_version
    ) REFERENCES eos_project_budget_binding (
        tenant_id, company_id, project_id, binding_id, binding_version
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_commitment_project FOREIGN KEY (
        tenant_id, project_id
    ) REFERENCES eos_project (
        tenant_id, project_id
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_commitment_account FOREIGN KEY (
        tenant_id, account_id
    ) REFERENCES eos_account (
        tenant_id, account_id
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_commitment_operation FOREIGN KEY (
        tenant_id, business_operation_id
    ) REFERENCES eos_business_operation (
        tenant_id, business_operation_id
    ) ON DELETE RESTRICT,
    CONSTRAINT ck_eos_budget_commitment_state CHECK (
        state IN ('RESERVED', 'COMMITTED', 'CONSUMED', 'RELEASED', 'EXPIRED')
    ),
    CONSTRAINT ck_eos_budget_commitment_amount CHECK (
        authorized_amount > 0
        AND consumed_amount >= 0
        AND consumed_amount <= authorized_amount
    ),
    CONSTRAINT ck_eos_budget_commitment_versions CHECK (
        book_version > 0 AND budget_version > 0
        AND binding_version > 0 AND version > 0
    ),
    CONSTRAINT ck_eos_budget_commitment_project_code CHECK (
        project_code ~ '^[A-Z0-9]{4}[DMSOIG][0-9]{6}$'
    ),
    CONSTRAINT ck_eos_budget_commitment_currency CHECK (
        currency ~ '^[A-Z]{3}$'
    ),
    CONSTRAINT ck_eos_budget_commitment_hashes CHECK (
        source_hash ~ '^sha256:[0-9a-f]{64}$'
        AND semantic_hash ~ '^sha256:[0-9a-f]{64}$'
    )
);

CREATE INDEX IF NOT EXISTS ix_eos_budget_commitment_budget_state
    ON eos_budget_commitment (
        tenant_id, company_id, budget_id, state, created_at
    );

CREATE INDEX IF NOT EXISTS ix_eos_budget_commitment_binding_state
    ON eos_budget_commitment (
        tenant_id, binding_id, state, created_at
    );

CREATE INDEX IF NOT EXISTS ix_eos_budget_commitment_expiry
    ON eos_budget_commitment (tenant_id, state, expires_at)
    WHERE state = 'RESERVED' AND expires_at IS NOT NULL;

CREATE OR REPLACE FUNCTION eos_guard_budget_commitment_transition()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Budget commitment cannot be deleted'
            USING ERRCODE = '55000';
    END IF;
    IF ROW(
        NEW.tenant_id, NEW.commitment_id, NEW.company_id,
        NEW.budget_book_id, NEW.book_version,
        NEW.budget_id, NEW.budget_version,
        NEW.binding_id, NEW.binding_version, NEW.project_id,
        NEW.project_code, NEW.account_id, NEW.account_code,
        NEW.currency, NEW.authorized_amount, NEW.source_kind,
        NEW.source_ref, NEW.source_hash, NEW.semantic_hash,
        NEW.business_operation_id, NEW.created_at
    ) IS DISTINCT FROM ROW(
        OLD.tenant_id, OLD.commitment_id, OLD.company_id,
        OLD.budget_book_id, OLD.book_version,
        OLD.budget_id, OLD.budget_version,
        OLD.binding_id, OLD.binding_version, OLD.project_id,
        OLD.project_code, OLD.account_id, OLD.account_code,
        OLD.currency, OLD.authorized_amount, OLD.source_kind,
        OLD.source_ref, OLD.source_hash, OLD.semantic_hash,
        OLD.business_operation_id, OLD.created_at
    ) THEN
        RAISE EXCEPTION 'Budget commitment identity is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF NEW.consumed_amount < OLD.consumed_amount THEN
        RAISE EXCEPTION 'Budget commitment consumption cannot decrease'
            USING ERRCODE = '55000';
    END IF;
    IF NOT (
        NEW.state = OLD.state
        OR (OLD.state = 'RESERVED' AND NEW.state IN ('COMMITTED', 'RELEASED', 'EXPIRED'))
        OR (OLD.state = 'COMMITTED' AND NEW.state IN ('COMMITTED', 'CONSUMED', 'RELEASED'))
    ) THEN
        RAISE EXCEPTION 'Invalid Budget commitment state transition'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_eos_budget_commitment_transition
BEFORE UPDATE OR DELETE ON eos_budget_commitment
FOR EACH ROW EXECUTE FUNCTION eos_guard_budget_commitment_transition();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2569_eos_budget_commitment',
    'Concurrent Budget reservation, commitment, consumption, release, and expiry control'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
