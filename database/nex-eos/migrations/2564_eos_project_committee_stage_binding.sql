BEGIN;

CREATE TABLE IF NOT EXISTS eos_project_app_stage_binding (
    tenant_id VARCHAR(128) NOT NULL,
    approval_case_id UUID NOT NULL,
    application_id UUID NOT NULL,
    application_revision INTEGER NOT NULL,
    stage_order INTEGER NOT NULL,
    target_role_ref VARCHAR(32) NOT NULL,
    target_approver_ref VARCHAR(128) NOT NULL,
    target_org_scope_ref UUID NOT NULL,
    position_id UUID NOT NULL,
    position_assignment_id UUID NOT NULL,
    position_assignment_version INTEGER NOT NULL,
    org_unit_version INTEGER NOT NULL,
    scope_membership_id UUID NOT NULL,
    scope_membership_version INTEGER NOT NULL,
    resolution_ref VARCHAR(128) NOT NULL,
    resolution_hash VARCHAR(71) NOT NULL,
    resolution_json TEXT NOT NULL,
    resolved_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_project_app_stage_binding PRIMARY KEY (
        tenant_id, approval_case_id, stage_order
    ),
    CONSTRAINT fk_eos_project_app_stage_binding_case FOREIGN KEY (
        tenant_id, approval_case_id, application_id, application_revision
    ) REFERENCES eos_project_app_approval (
        tenant_id, approval_case_id, application_id, application_revision
    ),
    CONSTRAINT ux_eos_project_app_stage_binding_approver UNIQUE (
        tenant_id, approval_case_id, target_approver_ref
    ),
    CONSTRAINT ck_eos_project_app_stage_binding_stage CHECK (
        stage_order BETWEEN 1 AND 5
    ),
    CONSTRAINT ck_eos_project_app_stage_binding_revision CHECK (
        application_revision > 0
    ),
    CONSTRAINT ck_eos_project_app_stage_binding_versions CHECK (
        position_assignment_version > 0
        AND org_unit_version > 0
        AND scope_membership_version > 0
    ),
    CONSTRAINT ck_eos_project_app_stage_binding_hash CHECK (
        resolution_hash ~ '^sha256:[0-9a-f]{64}$'
    )
);

CREATE INDEX IF NOT EXISTS ix_eos_project_app_stage_binding_target
    ON eos_project_app_stage_binding (
        tenant_id, target_approver_ref, stage_order
    );

CREATE OR REPLACE FUNCTION eos_guard_project_app_stage_binding_immutable()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Project committee stage bindings are immutable'
        USING ERRCODE = '55000';
END;
$$;

DROP TRIGGER IF EXISTS trg_eos_project_app_stage_binding_immutable
    ON eos_project_app_stage_binding;
CREATE TRIGGER trg_eos_project_app_stage_binding_immutable
BEFORE UPDATE OR DELETE ON eos_project_app_stage_binding
FOR EACH ROW EXECUTE FUNCTION eos_guard_project_app_stage_binding_immutable();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2564_eos_project_committee_stage_binding',
    'Immutable Project committee concrete approver and organization binding'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
