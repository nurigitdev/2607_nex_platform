BEGIN;

ALTER TABLE eos_voucher_candidate
    ADD COLUMN IF NOT EXISTS voucher_no VARCHAR(24) NULL,
    ADD COLUMN IF NOT EXISTS spend_execution_id UUID NULL,
    ADD COLUMN IF NOT EXISTS spend_execution_hash VARCHAR(71) NULL,
    ADD COLUMN IF NOT EXISTS bound_execution_amount NUMERIC(20, 4) NULL,
    ADD COLUMN IF NOT EXISTS evidence_set_hash VARCHAR(71) NULL;

ALTER TABLE eos_voucher_candidate
    ADD CONSTRAINT fk_eos_candidate_spend_execution
        FOREIGN KEY (tenant_id, spend_execution_id)
        REFERENCES eos_spend_execution (tenant_id, execution_id),
    ADD CONSTRAINT ck_eos_candidate_voucher_no_shape CHECK (
        voucher_no IS NULL OR length(voucher_no) = 24
    ),
    ADD CONSTRAINT ck_eos_candidate_spend_binding CHECK (
        (
            voucher_no IS NULL
            AND spend_execution_id IS NULL
            AND spend_execution_hash IS NULL
            AND bound_execution_amount IS NULL
            AND evidence_set_hash IS NULL
        )
        OR (
            voucher_no IS NOT NULL
            AND spend_execution_id IS NOT NULL
            AND spend_execution_hash IS NOT NULL
            AND bound_execution_amount > 0
            AND evidence_set_hash IS NOT NULL
        )
    );

CREATE UNIQUE INDEX IF NOT EXISTS ux_eos_candidate_voucher_no
    ON eos_voucher_candidate (tenant_id, company_id, voucher_no)
    WHERE voucher_no IS NOT NULL;

CREATE INDEX IF NOT EXISTS ix_eos_candidate_spend_execution
    ON eos_voucher_candidate (tenant_id, spend_execution_id);

CREATE OR REPLACE FUNCTION eos_guard_voucher_execution_binding()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.voucher_no IS DISTINCT FROM OLD.voucher_no
       OR NEW.spend_execution_id IS DISTINCT FROM OLD.spend_execution_id
       OR NEW.spend_execution_hash IS DISTINCT FROM OLD.spend_execution_hash
       OR NEW.bound_execution_amount IS DISTINCT FROM OLD.bound_execution_amount
       OR NEW.evidence_set_hash IS DISTINCT FROM OLD.evidence_set_hash THEN
        RAISE EXCEPTION 'Voucher execution binding is immutable'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_eos_voucher_execution_binding
BEFORE UPDATE ON eos_voucher_candidate
FOR EACH ROW EXECUTE FUNCTION eos_guard_voucher_execution_binding();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2558_eos_voucher_execution_binding',
    'Immutable VoucherCandidate number and SpendExecution evidence binding'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
