BEGIN;

CREATE TABLE IF NOT EXISTS eos_budget_request (
    tenant_id VARCHAR(128) NOT NULL,
    request_id UUID NOT NULL,
    company_id UUID NOT NULL,
    budget_book_id UUID NOT NULL,
    amendment_kind VARCHAR(24) NOT NULL,
    requester_subject_id VARCHAR(128) NOT NULL,
    state VARCHAR(32) NOT NULL,
    current_revision_no INTEGER NOT NULL,
    submitted_revision_no INTEGER,
    version INTEGER NOT NULL,
    approval_case_id UUID,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    submitted_at TIMESTAMPTZ,
    decided_at TIMESTAMPTZ,
    PRIMARY KEY (tenant_id, request_id),
    CONSTRAINT fk_eos_budget_request_company FOREIGN KEY (
        tenant_id, company_id
    ) REFERENCES eos_legal_entity (
        tenant_id, company_id
    ) ON DELETE RESTRICT,
    CONSTRAINT ck_eos_budget_request_kind CHECK (
        amendment_kind IN (
            'INITIAL', 'INCREASE', 'DECREASE', 'TRANSFER', 'POLICY_CHANGE'
        )
    ),
    CONSTRAINT ck_eos_budget_request_state CHECK (
        state IN (
            'DRAFT', 'SUBMITTED', 'RETURNED_FOR_CORRECTION',
            'APPROVED', 'REJECTED'
        )
    ),
    CONSTRAINT ck_eos_budget_request_versions CHECK (
        current_revision_no > 0 AND version > 0
    )
);

CREATE INDEX IF NOT EXISTS ix_eos_budget_request_owner
    ON eos_budget_request (
        tenant_id, requester_subject_id, state, updated_at DESC
    );

CREATE INDEX IF NOT EXISTS ix_eos_budget_request_book
    ON eos_budget_request (
        tenant_id, company_id, budget_book_id, amendment_kind, updated_at DESC
    );

CREATE TABLE IF NOT EXISTS eos_budget_request_revision (
    tenant_id VARCHAR(128) NOT NULL,
    request_id UUID NOT NULL,
    revision_no INTEGER NOT NULL,
    revision_id UUID NOT NULL,
    predecessor_revision_no INTEGER,
    expected_book_version INTEGER NOT NULL,
    requested_posting_policy VARCHAR(24),
    effective_date DATE NOT NULL,
    rationale TEXT NOT NULL,
    attachment_manifest JSONB NOT NULL,
    attachment_manifest_hash VARCHAR(71) NOT NULL,
    revision_hash VARCHAR(71) NOT NULL,
    created_by_subject_id VARCHAR(128) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (tenant_id, request_id, revision_no),
    CONSTRAINT ux_eos_budget_request_revision_id UNIQUE (
        tenant_id, revision_id
    ),
    CONSTRAINT ux_eos_budget_request_revision_hash UNIQUE (
        tenant_id, request_id, revision_hash
    ),
    CONSTRAINT fk_eos_budget_request_revision FOREIGN KEY (
        tenant_id, request_id
    ) REFERENCES eos_budget_request (
        tenant_id, request_id
    ) ON DELETE RESTRICT,
    CONSTRAINT ck_eos_budget_request_revision_no CHECK (
        revision_no > 0
        AND (predecessor_revision_no IS NULL OR predecessor_revision_no > 0)
        AND expected_book_version > 0
    ),
    CONSTRAINT ck_eos_budget_request_revision_policy CHECK (
        requested_posting_policy IS NULL
        OR requested_posting_policy IN ('CHILD_ONLY', 'MOTHER_AND_CHILD')
    ),
    CONSTRAINT ck_eos_budget_request_revision_hashes CHECK (
        attachment_manifest_hash ~ '^sha256:[0-9a-f]{64}$'
        AND revision_hash ~ '^sha256:[0-9a-f]{64}$'
    ),
    CONSTRAINT ck_eos_budget_request_attachment_manifest CHECK (
        jsonb_typeof(attachment_manifest) = 'array'
    )
);

CREATE TABLE IF NOT EXISTS eos_budget_request_line (
    tenant_id VARCHAR(128) NOT NULL,
    request_id UUID NOT NULL,
    revision_no INTEGER NOT NULL,
    line_no INTEGER NOT NULL,
    allocation_target VARCHAR(24) NOT NULL,
    change_direction VARCHAR(16) NOT NULL,
    project_id UUID NOT NULL,
    project_code VARCHAR(11) NOT NULL,
    account_id UUID NOT NULL,
    account_code VARCHAR(64) NOT NULL,
    currency CHAR(3) NOT NULL,
    amount NUMERIC(20, 4) NOT NULL,
    current_budget_id UUID,
    expected_budget_version INTEGER,
    current_binding_id UUID,
    expected_binding_version INTEGER,
    line_hash VARCHAR(71) NOT NULL,
    PRIMARY KEY (tenant_id, request_id, revision_no, line_no),
    CONSTRAINT ux_eos_budget_request_line_hash UNIQUE (
        tenant_id, request_id, revision_no, line_hash
    ),
    CONSTRAINT fk_eos_budget_request_line_revision FOREIGN KEY (
        tenant_id, request_id, revision_no
    ) REFERENCES eos_budget_request_revision (
        tenant_id, request_id, revision_no
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_request_line_project FOREIGN KEY (
        tenant_id, project_id
    ) REFERENCES eos_project (
        tenant_id, project_id
    ) ON DELETE RESTRICT,
    CONSTRAINT fk_eos_budget_request_line_account FOREIGN KEY (
        tenant_id, account_id
    ) REFERENCES eos_account (
        tenant_id, account_id
    ) ON DELETE RESTRICT,
    CONSTRAINT ck_eos_budget_request_line_number CHECK (line_no > 0),
    CONSTRAINT ck_eos_budget_request_line_target CHECK (
        allocation_target IN (
            'MOTHER_DIRECT', 'CHILD_PROJECT', 'UNALLOCATED_POOL'
        )
    ),
    CONSTRAINT ck_eos_budget_request_line_direction CHECK (
        change_direction IN ('INCREASE', 'DECREASE')
    ),
    CONSTRAINT ck_eos_budget_request_line_project_code CHECK (
        project_code ~ '^[A-Z0-9]{4}[DMSOIG][0-9]{6}$'
    ),
    CONSTRAINT ck_eos_budget_request_line_currency CHECK (
        currency ~ '^[A-Z]{3}$'
    ),
    CONSTRAINT ck_eos_budget_request_line_amount CHECK (amount > 0),
    CONSTRAINT ck_eos_budget_request_line_versions CHECK (
        (current_budget_id IS NULL AND expected_budget_version IS NULL)
        OR (current_budget_id IS NOT NULL AND expected_budget_version > 0)
    ),
    CONSTRAINT ck_eos_budget_request_line_binding_versions CHECK (
        (current_binding_id IS NULL AND expected_binding_version IS NULL)
        OR (current_binding_id IS NOT NULL AND expected_binding_version > 0)
    ),
    CONSTRAINT ck_eos_budget_request_line_hash CHECK (
        line_hash ~ '^sha256:[0-9a-f]{64}$'
    )
);

CREATE OR REPLACE FUNCTION eos_reject_budget_request_revision_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Budget request revisions and lines are immutable'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER trg_eos_budget_request_revision_immutable
BEFORE UPDATE OR DELETE ON eos_budget_request_revision
FOR EACH ROW EXECUTE FUNCTION eos_reject_budget_request_revision_mutation();

CREATE TRIGGER trg_eos_budget_request_line_immutable
BEFORE UPDATE OR DELETE ON eos_budget_request_line
FOR EACH ROW EXECUTE FUNCTION eos_reject_budget_request_revision_mutation();

CREATE OR REPLACE FUNCTION eos_guard_budget_request_identity()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Budget request cannot be deleted'
            USING ERRCODE = '55000';
    END IF;
    IF ROW(
        NEW.tenant_id, NEW.request_id, NEW.company_id,
        NEW.budget_book_id, NEW.amendment_kind,
        NEW.requester_subject_id, NEW.created_at
    ) IS DISTINCT FROM ROW(
        OLD.tenant_id, OLD.request_id, OLD.company_id,
        OLD.budget_book_id, OLD.amendment_kind,
        OLD.requester_subject_id, OLD.created_at
    ) THEN
        RAISE EXCEPTION 'Budget request identity is immutable'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_eos_budget_request_identity_immutable
BEFORE UPDATE OR DELETE ON eos_budget_request
FOR EACH ROW EXECUTE FUNCTION eos_guard_budget_request_identity();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2568_eos_budget_request_revision',
    'Immutable Budget request revisions and explicit Account allocation lines'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
