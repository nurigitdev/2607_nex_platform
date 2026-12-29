BEGIN;
CREATE INDEX ix_eos_hr_cancellation_original
    ON eos_business_operation
    (tenant_id, ((result_json -> 'hr_effect_authority') ->> 'original_document_id'))
    WHERE operation = 'HR.LEAVE.CANCEL' AND commit_state = 'COMMITTED';
INSERT INTO schema_migrations(version,description) VALUES
    ('2583_eos_hr_cancellation_lookup','Bounded committed cancellation lookup by original document');
COMMIT;
