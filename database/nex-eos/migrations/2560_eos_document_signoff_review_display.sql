BEGIN;

ALTER TABLE eos_document_signoff_context
    ADD COLUMN IF NOT EXISTS display_snapshot JSONB NOT NULL
        DEFAULT '{}'::jsonb;

ALTER TABLE eos_document_signoff_context
    ADD CONSTRAINT ck_eos_doc_signoff_display_snapshot CHECK (
        jsonb_typeof(display_snapshot) = 'object'
    );

INSERT INTO schema_migrations (version, description)
VALUES (
    '2560_eos_document_signoff_review_display',
    'Immutable proposal title, content, and attachment review snapshot'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
