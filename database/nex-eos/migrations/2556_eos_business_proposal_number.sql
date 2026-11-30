BEGIN;

ALTER TABLE eos_business_proposal
    ADD COLUMN IF NOT EXISTS proposal_no VARCHAR(24) NULL;

CREATE UNIQUE INDEX IF NOT EXISTS ux_eos_business_proposal_no
    ON eos_business_proposal (tenant_id, company_id, proposal_no)
    WHERE proposal_no IS NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'ck_eos_business_proposal_no'
          AND conrelid = 'eos_business_proposal'::regclass
    ) THEN
        ALTER TABLE eos_business_proposal
            ADD CONSTRAINT ck_eos_business_proposal_no CHECK (
                proposal_no IS NULL
                OR proposal_no ~ '^[A-Z0-9]{4}-[A-Z0-9]{4}-BP-[0-9]{4}-[0-9]{6}$'
            );
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION eos_guard_business_proposal_number()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.proposal_no IS DISTINCT FROM OLD.proposal_no THEN
        RAISE EXCEPTION 'Business proposal number is immutable'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_eos_business_proposal_number_immutable
BEFORE UPDATE OF proposal_no ON eos_business_proposal
FOR EACH ROW EXECUTE FUNCTION eos_guard_business_proposal_number();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2556_eos_business_proposal_number',
    'Project-scoped immutable BusinessProposal number admission'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
