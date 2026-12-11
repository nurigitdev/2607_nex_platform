BEGIN;

-- The authority rows are immutable in steady state.  This migration is the
-- only controlled rewrite needed to attach an explicit authority basis to
-- historical D12-backed rows.
DROP TRIGGER IF EXISTS trg_eos_project_budget_binding_immutable
    ON eos_project_budget_binding;

ALTER TABLE eos_project_budget_binding
    ADD COLUMN IF NOT EXISTS authority_basis_kind VARCHAR(32),
    ADD COLUMN IF NOT EXISTS authority_basis_ref VARCHAR(256),
    ADD COLUMN IF NOT EXISTS authority_basis_hash VARCHAR(71),
    ALTER COLUMN approved_work_set_revision DROP NOT NULL;

UPDATE eos_project_budget_binding AS binding
SET authority_basis_kind = 'D12_WORK_SET',
    authority_basis_ref = (
        'eos.project-work-code-set:' || work_set.work_set_id::text
        || ':revision:' || work_set.revision::text
    ),
    authority_basis_hash = work_set.work_set_hash
FROM eos_project_work_code_set AS work_set
WHERE binding.authority_basis_kind IS NULL
  AND work_set.tenant_id = binding.tenant_id
  AND work_set.project_id = binding.project_id
  AND work_set.revision = binding.approved_work_set_revision;

ALTER TABLE eos_project_budget_binding
    ALTER COLUMN authority_basis_kind SET NOT NULL,
    ALTER COLUMN authority_basis_ref SET NOT NULL,
    ALTER COLUMN authority_basis_hash SET NOT NULL,
    DROP CONSTRAINT IF EXISTS ck_eos_project_budget_authority_basis;

ALTER TABLE eos_project_budget_binding
    ADD CONSTRAINT ck_eos_project_budget_authority_basis CHECK (
        authority_basis_hash ~ '^sha256:[0-9a-f]{64}$'
        AND (
            (
                authority_basis_kind = 'D12_WORK_SET'
                AND approved_work_set_revision IS NOT NULL
            )
            OR (
                authority_basis_kind = 'PROJECT_COMMITTEE_INITIAL'
                AND approved_work_set_revision IS NULL
            )
        )
    );

CREATE INDEX IF NOT EXISTS ix_eos_project_budget_authority_basis
    ON eos_project_budget_binding (
        tenant_id, authority_basis_kind, authority_basis_ref
    );

ALTER TABLE eos_budget_request_revision
    ADD COLUMN IF NOT EXISTS source_kind VARCHAR(64),
    ADD COLUMN IF NOT EXISTS source_application_id UUID,
    ADD COLUMN IF NOT EXISTS source_project_request_code VARCHAR(11),
    ADD COLUMN IF NOT EXISTS source_application_revision INTEGER,
    ADD COLUMN IF NOT EXISTS source_application_request_hash VARCHAR(71),
    ADD COLUMN IF NOT EXISTS source_budget_intent_hash VARCHAR(71),
    ADD COLUMN IF NOT EXISTS authority_kind VARCHAR(32);

ALTER TABLE eos_budget_request_revision
    DROP CONSTRAINT IF EXISTS ck_eos_budget_request_source_lineage;

ALTER TABLE eos_budget_request_revision
    ADD CONSTRAINT ck_eos_budget_request_source_lineage CHECK (
        (
            source_kind IS NULL
            AND source_application_id IS NULL
            AND source_project_request_code IS NULL
            AND source_application_revision IS NULL
            AND source_application_request_hash IS NULL
            AND source_budget_intent_hash IS NULL
            AND authority_kind IS NULL
        )
        OR (
            source_kind = 'PROJECT_APPLICATION_BUDGET_INTENT'
            AND source_application_id IS NOT NULL
            AND source_project_request_code ~ '^[A-Z0-9]{4}R[0-9]{6}$'
            AND source_application_revision > 0
            AND source_application_request_hash ~ '^sha256:[0-9a-f]{64}$'
            AND source_budget_intent_hash ~ '^sha256:[0-9a-f]{64}$'
            AND authority_kind = 'PROJECT_COMMITTEE_INITIAL'
        )
    );

CREATE UNIQUE INDEX IF NOT EXISTS ux_eos_budget_request_project_initial_source
    ON eos_budget_request_revision (
        tenant_id, source_application_id, source_application_revision,
        source_budget_intent_hash
    )
    WHERE source_kind = 'PROJECT_APPLICATION_BUDGET_INTENT';

CREATE TRIGGER trg_eos_project_budget_binding_immutable
BEFORE UPDATE OR DELETE ON eos_project_budget_binding
FOR EACH ROW EXECUTE FUNCTION eos_reject_approved_budget_authority_mutation();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2573_eos_initial_budget_authority_basis',
    'Initial Project Budget committee authority basis and source lineage'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
