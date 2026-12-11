BEGIN;

CREATE OR REPLACE FUNCTION eos_reject_approved_budget_authority_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Approved Budget authority table % is immutable', TG_TABLE_NAME
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER trg_eos_budget_book_immutable
BEFORE UPDATE OR DELETE ON eos_budget_book
FOR EACH ROW EXECUTE FUNCTION eos_reject_approved_budget_authority_mutation();

CREATE TRIGGER trg_eos_budget_immutable
BEFORE UPDATE OR DELETE ON eos_budget
FOR EACH ROW EXECUTE FUNCTION eos_reject_approved_budget_authority_mutation();

CREATE TRIGGER trg_eos_project_budget_binding_immutable
BEFORE UPDATE OR DELETE ON eos_project_budget_binding
FOR EACH ROW EXECUTE FUNCTION eos_reject_approved_budget_authority_mutation();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2571_eos_budget_authority_immutability',
    'Database-enforced immutability for approved Budget authority revisions'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
