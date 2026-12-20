BEGIN;

CREATE TABLE IF NOT EXISTS eos_org_unit_history (
    tenant_id VARCHAR(128) NOT NULL,
    unit_history_id UUID NOT NULL,
    org_unit_id UUID NOT NULL,
    event_kind VARCHAR(32) NOT NULL,
    org_unit_code VARCHAR(64) NOT NULL,
    name VARCHAR(256) NOT NULL,
    org_unit_type VARCHAR(16) NOT NULL,
    parent_org_unit_id UUID NULL,
    org_status VARCHAR(16) NOT NULL,
    source_version INTEGER NOT NULL,
    unit_valid_from TIMESTAMPTZ NOT NULL,
    unit_valid_to TIMESTAMPTZ NULL,
    effective_at TIMESTAMPTZ NOT NULL,
    actor_subject_id VARCHAR(128) NOT NULL,
    source_event_id VARCHAR(512) NOT NULL,
    source_event_hash VARCHAR(71) NOT NULL,
    correlation_id VARCHAR(512) NOT NULL,
    causation_id VARCHAR(512) NOT NULL,
    history_origin VARCHAR(16) NOT NULL,
    history_completeness VARCHAR(32) NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_org_unit_history PRIMARY KEY (tenant_id, unit_history_id),
    CONSTRAINT ux_eos_org_unit_history_version UNIQUE (
        tenant_id, org_unit_id, source_version
    ),
    CONSTRAINT fk_eos_org_unit_history_unit FOREIGN KEY (tenant_id, org_unit_id)
        REFERENCES eos_org_unit (tenant_id, org_unit_id),
    CONSTRAINT ck_eos_org_unit_history_event CHECK (
        event_kind IN (
            'BASELINE_ACTIVE', 'BASELINE_INACTIVE', 'CREATED', 'REVISED',
            'REPARENTED', 'STATUS_CHANGED'
        )
    ),
    CONSTRAINT ck_eos_org_unit_history_type CHECK (
        org_unit_type IN ('PART', 'TEAM', 'GROUP', 'COMPANY')
    ),
    CONSTRAINT ck_eos_org_unit_history_status CHECK (
        org_status IN ('ACTIVE', 'INACTIVE')
    ),
    CONSTRAINT ck_eos_org_unit_history_source_version CHECK (source_version > 0),
    CONSTRAINT ck_eos_org_unit_history_period CHECK (
        unit_valid_to IS NULL OR unit_valid_to >= unit_valid_from
    ),
    CONSTRAINT ck_eos_org_unit_history_origin CHECK (
        history_origin IN ('LIVE', 'BACKFILL')
    ),
    CONSTRAINT ck_eos_org_unit_history_completeness CHECK (
        history_completeness IN (
            'COMPLETE', 'COMPLETE_FROM_FOUNDATION', 'PARTIAL_PRE_FOUNDATION'
        )
    ),
    CONSTRAINT ck_eos_org_unit_history_hash CHECK (
        source_event_hash ~ '^sha256:[0-9a-f]{64}$'
    )
);

CREATE INDEX IF NOT EXISTS ix_eos_org_unit_history_unit
    ON eos_org_unit_history (
        tenant_id, org_unit_id, effective_at, source_version
    );
CREATE INDEX IF NOT EXISTS ix_eos_org_unit_history_parent
    ON eos_org_unit_history (tenant_id, parent_org_unit_id, effective_at);

CREATE TABLE IF NOT EXISTS eos_org_membership_history (
    tenant_id VARCHAR(128) NOT NULL,
    membership_history_id UUID NOT NULL,
    org_membership_id UUID NOT NULL,
    org_unit_id UUID NOT NULL,
    event_kind VARCHAR(32) NOT NULL,
    principal_ref_type VARCHAR(32) NOT NULL,
    principal_id VARCHAR(128) NOT NULL,
    membership_kind VARCHAR(16) NOT NULL,
    membership_status VARCHAR(16) NOT NULL,
    source_version INTEGER NOT NULL,
    membership_valid_from TIMESTAMPTZ NOT NULL,
    membership_valid_to TIMESTAMPTZ NULL,
    effective_at TIMESTAMPTZ NOT NULL,
    actor_subject_id VARCHAR(128) NOT NULL,
    source_event_id VARCHAR(512) NOT NULL,
    source_event_hash VARCHAR(71) NOT NULL,
    correlation_id VARCHAR(512) NOT NULL,
    causation_id VARCHAR(512) NOT NULL,
    history_origin VARCHAR(16) NOT NULL,
    history_completeness VARCHAR(32) NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_org_membership_history PRIMARY KEY (
        tenant_id, membership_history_id
    ),
    CONSTRAINT ux_eos_org_membership_history_version UNIQUE (
        tenant_id, org_membership_id, source_version
    ),
    CONSTRAINT fk_eos_org_membership_history_membership FOREIGN KEY (
        tenant_id, org_membership_id
    ) REFERENCES eos_org_membership (tenant_id, org_membership_id),
    CONSTRAINT fk_eos_org_membership_history_unit FOREIGN KEY (
        tenant_id, org_unit_id
    ) REFERENCES eos_org_unit (tenant_id, org_unit_id),
    CONSTRAINT ck_eos_org_membership_history_event CHECK (
        event_kind IN (
            'BASELINE_ACTIVE', 'BASELINE_INACTIVE', 'ASSIGNED', 'REVISED',
            'ENDED', 'REACTIVATED'
        )
    ),
    CONSTRAINT ck_eos_org_membership_history_kind CHECK (
        membership_kind IN ('PRIMARY', 'SECONDARY')
    ),
    CONSTRAINT ck_eos_org_membership_history_status CHECK (
        membership_status IN ('ACTIVE', 'INACTIVE')
    ),
    CONSTRAINT ck_eos_org_membership_history_source_version CHECK (
        source_version > 0
    ),
    CONSTRAINT ck_eos_org_membership_history_period CHECK (
        membership_valid_to IS NULL
        OR membership_valid_to >= membership_valid_from
    ),
    CONSTRAINT ck_eos_org_membership_history_origin CHECK (
        history_origin IN ('LIVE', 'BACKFILL')
    ),
    CONSTRAINT ck_eos_org_membership_history_completeness CHECK (
        history_completeness IN (
            'COMPLETE', 'COMPLETE_FROM_FOUNDATION', 'PARTIAL_PRE_FOUNDATION'
        )
    ),
    CONSTRAINT ck_eos_org_membership_history_hash CHECK (
        source_event_hash ~ '^sha256:[0-9a-f]{64}$'
    )
);

CREATE INDEX IF NOT EXISTS ix_eos_org_membership_history_subject
    ON eos_org_membership_history (
        tenant_id, principal_ref_type, principal_id, effective_at, source_version
    );
CREATE INDEX IF NOT EXISTS ix_eos_org_membership_history_unit
    ON eos_org_membership_history (tenant_id, org_unit_id, effective_at);

CREATE TABLE IF NOT EXISTS eos_position_assignment_history (
    tenant_id VARCHAR(128) NOT NULL,
    assignment_history_id UUID NOT NULL,
    position_assignment_id UUID NOT NULL,
    position_id UUID NOT NULL,
    event_kind VARCHAR(32) NOT NULL,
    position_type VARCHAR(32) NOT NULL,
    org_unit_id UUID NOT NULL,
    principal_ref_type VARCHAR(32) NOT NULL,
    principal_id VARCHAR(128) NOT NULL,
    assignment_status VARCHAR(16) NOT NULL,
    source_version INTEGER NOT NULL,
    assignment_valid_from TIMESTAMPTZ NOT NULL,
    assignment_valid_to TIMESTAMPTZ NULL,
    effective_at TIMESTAMPTZ NOT NULL,
    actor_subject_id VARCHAR(128) NOT NULL,
    source_event_id VARCHAR(512) NOT NULL,
    source_event_hash VARCHAR(71) NOT NULL,
    correlation_id VARCHAR(512) NOT NULL,
    causation_id VARCHAR(512) NOT NULL,
    history_origin VARCHAR(16) NOT NULL,
    history_completeness VARCHAR(32) NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_eos_position_assignment_history PRIMARY KEY (
        tenant_id, assignment_history_id
    ),
    CONSTRAINT ux_eos_position_assignment_history_version UNIQUE (
        tenant_id, position_assignment_id, source_version
    ),
    CONSTRAINT fk_eos_position_assignment_history_assignment FOREIGN KEY (
        tenant_id, position_assignment_id
    ) REFERENCES eos_position_assignment (tenant_id, position_assignment_id),
    CONSTRAINT fk_eos_position_assignment_history_position FOREIGN KEY (
        tenant_id, position_id
    ) REFERENCES eos_position (tenant_id, position_id),
    CONSTRAINT fk_eos_position_assignment_history_unit FOREIGN KEY (
        tenant_id, org_unit_id
    ) REFERENCES eos_org_unit (tenant_id, org_unit_id),
    CONSTRAINT ck_eos_position_assignment_history_event CHECK (
        event_kind IN (
            'BASELINE_ACTIVE', 'BASELINE_INACTIVE', 'ASSIGNED', 'ENDED',
            'REACTIVATED'
        )
    ),
    CONSTRAINT ck_eos_position_assignment_history_position CHECK (
        position_type IN (
            'PART_LEAD', 'TEAM_LEAD', 'GROUP_LEAD', 'CEO', 'CHAIRMAN'
        )
    ),
    CONSTRAINT ck_eos_position_assignment_history_status CHECK (
        assignment_status IN ('ACTIVE', 'INACTIVE')
    ),
    CONSTRAINT ck_eos_position_assignment_history_source_version CHECK (
        source_version > 0
    ),
    CONSTRAINT ck_eos_position_assignment_history_period CHECK (
        assignment_valid_to IS NULL
        OR assignment_valid_to >= assignment_valid_from
    ),
    CONSTRAINT ck_eos_position_assignment_history_origin CHECK (
        history_origin IN ('LIVE', 'BACKFILL')
    ),
    CONSTRAINT ck_eos_position_assignment_history_completeness CHECK (
        history_completeness IN (
            'COMPLETE', 'COMPLETE_FROM_FOUNDATION', 'PARTIAL_PRE_FOUNDATION'
        )
    ),
    CONSTRAINT ck_eos_position_assignment_history_hash CHECK (
        source_event_hash ~ '^sha256:[0-9a-f]{64}$'
    )
);

CREATE INDEX IF NOT EXISTS ix_eos_position_assignment_history_principal
    ON eos_position_assignment_history (
        tenant_id, principal_ref_type, principal_id, effective_at, source_version
    );
CREATE INDEX IF NOT EXISTS ix_eos_position_assignment_history_unit
    ON eos_position_assignment_history (
        tenant_id, org_unit_id, position_type, effective_at
    );

CREATE OR REPLACE FUNCTION eos_guard_organization_history_immutable()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Organization history is append-only'
        USING ERRCODE = '55000';
END;
$$;

DROP TRIGGER IF EXISTS trg_eos_org_unit_history_immutable
    ON eos_org_unit_history;
CREATE TRIGGER trg_eos_org_unit_history_immutable
BEFORE UPDATE OR DELETE ON eos_org_unit_history
FOR EACH ROW EXECUTE FUNCTION eos_guard_organization_history_immutable();

DROP TRIGGER IF EXISTS trg_eos_org_membership_history_immutable
    ON eos_org_membership_history;
CREATE TRIGGER trg_eos_org_membership_history_immutable
BEFORE UPDATE OR DELETE ON eos_org_membership_history
FOR EACH ROW EXECUTE FUNCTION eos_guard_organization_history_immutable();

DROP TRIGGER IF EXISTS trg_eos_position_assignment_history_immutable
    ON eos_position_assignment_history;
CREATE TRIGGER trg_eos_position_assignment_history_immutable
BEFORE UPDATE OR DELETE ON eos_position_assignment_history
FOR EACH ROW EXECUTE FUNCTION eos_guard_organization_history_immutable();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2579_eos_organization_history',
    'Append-only organization, membership, and leadership history foundation'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
