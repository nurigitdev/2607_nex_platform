BEGIN;
ALTER TABLE hr_approval_effect_receipt
    ADD COLUMN source_schema_version TEXT NOT NULL DEFAULT 'legacy.v1',
    ADD COLUMN effect_id TEXT,
    ADD COLUMN event_id TEXT,
    ADD COLUMN event_payload_hash TEXT,
    ADD COLUMN authority_receipt_json JSONB;
ALTER TABLE hr_approval_effect_receipt ADD CONSTRAINT ck_hr_effect_source_shape CHECK (
    source_schema_version = 'legacy.v1' OR (
        source_schema_version = 'eos.hr-approved-effect.v2'
        AND effect_id IS NOT NULL AND event_id IS NOT NULL
        AND event_payload_hash IS NOT NULL AND authority_receipt_json IS NOT NULL
        AND jsonb_typeof(authority_receipt_json) = 'object'
    )
);
CREATE UNIQUE INDEX ux_hr_effect_tenant_identity ON hr_approval_effect_receipt(tenant_id,effect_id)
    WHERE effect_id IS NOT NULL;
CREATE UNIQUE INDEX ux_hr_effect_tenant_event ON hr_approval_effect_receipt(tenant_id,event_id)
    WHERE event_id IS NOT NULL;
INSERT INTO schema_migrations(version,description) VALUES
    ('2708_hr_effect_source_authority','Immutable typed EOS source and HR receipt binding');
COMMIT;
