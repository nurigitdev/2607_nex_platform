BEGIN;

ALTER TABLE eos_voucher_candidate_revision
    ADD COLUMN IF NOT EXISTS evidence_set_hash VARCHAR(71) NULL,
    ADD COLUMN IF NOT EXISTS evidence_snapshot JSONB NULL;

ALTER TABLE eos_voucher_candidate_revision
    ADD CONSTRAINT ck_eos_candidate_revision_evidence_snapshot CHECK (
        (
            evidence_set_hash IS NULL
            AND evidence_snapshot IS NULL
        )
        OR (
            evidence_set_hash ~ '^sha256:[0-9a-f]{64}$'
            AND jsonb_typeof(evidence_snapshot) = 'array'
            AND jsonb_array_length(evidence_snapshot) > 0
        )
    );

INSERT INTO schema_migrations (version, description)
VALUES (
    '2565_eos_voucher_revision_evidence_snapshot',
    'Revision-scoped immutable SpendExecution evidence snapshot'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
