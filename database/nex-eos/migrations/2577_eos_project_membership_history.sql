BEGIN;

CREATE TABLE IF NOT EXISTS eos_project_membership_history (
    tenant_id VARCHAR(128) NOT NULL,
    membership_history_id UUID NOT NULL,
    project_membership_id UUID NOT NULL,
    project_id UUID NOT NULL,
    subject_id VARCHAR(128) NOT NULL,
    event_kind VARCHAR(32) NOT NULL,
    member_role VARCHAR(32) NOT NULL,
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
    CONSTRAINT pk_eos_project_membership_history PRIMARY KEY (
        tenant_id, membership_history_id
    ),
    CONSTRAINT ux_eos_project_membership_history_version UNIQUE (
        tenant_id, project_membership_id, source_version
    ),
    CONSTRAINT fk_eos_project_membership_history_membership FOREIGN KEY (
        tenant_id, project_membership_id
    ) REFERENCES eos_project_member (tenant_id, project_membership_id),
    CONSTRAINT fk_eos_project_membership_history_project FOREIGN KEY (
        tenant_id, project_id
    ) REFERENCES eos_project (tenant_id, project_id),
    CONSTRAINT ck_eos_project_membership_history_event CHECK (
        event_kind IN (
            'BASELINE_ACTIVE', 'BASELINE_REMOVED', 'ADDED',
            'ROLE_CHANGED', 'REMOVED', 'REACTIVATED'
        )
    ),
    CONSTRAINT ck_eos_project_membership_history_role CHECK (
        member_role IN ('OWNER', 'MANAGER', 'MEMBER', 'VIEWER')
    ),
    CONSTRAINT ck_eos_project_membership_history_status CHECK (
        membership_status IN ('ACTIVE', 'REMOVED')
    ),
    CONSTRAINT ck_eos_project_membership_history_source_version CHECK (
        source_version > 0
    ),
    CONSTRAINT ck_eos_project_membership_history_period CHECK (
        membership_valid_to IS NULL
        OR membership_valid_to >= membership_valid_from
    ),
    CONSTRAINT ck_eos_project_membership_history_origin CHECK (
        history_origin IN ('LIVE', 'BACKFILL')
    ),
    CONSTRAINT ck_eos_project_membership_history_completeness CHECK (
        history_completeness IN (
            'COMPLETE', 'COMPLETE_FROM_FOUNDATION',
            'PARTIAL_PRE_FOUNDATION'
        )
    ),
    CONSTRAINT ck_eos_project_membership_history_hash CHECK (
        source_event_hash ~ '^sha256:[0-9a-f]{64}$'
    )
);

CREATE INDEX IF NOT EXISTS ix_eos_project_membership_history_subject
    ON eos_project_membership_history (
        tenant_id, subject_id, effective_at, source_version
    );

CREATE INDEX IF NOT EXISTS ix_eos_project_membership_history_project
    ON eos_project_membership_history (
        tenant_id, project_id, effective_at, source_version
    );

WITH baseline AS (
    SELECT
        member.*,
        CASE
            WHEN member.status = 'ACTIVE' THEN 'BASELINE_ACTIVE'
            ELSE 'BASELINE_REMOVED'
        END AS baseline_event_kind,
        CASE
            WHEN member.status = 'ACTIVE' THEN member.valid_from
            ELSE member.valid_to
        END AS baseline_effective_at,
        CASE
            WHEN member.status = 'REMOVED'
                THEN member.removed_by_subject_id
            ELSE member.created_by_subject_id
        END AS baseline_actor,
        CASE
            WHEN member.version = 1
                OR (member.status = 'REMOVED' AND member.version = 2)
                THEN 'COMPLETE_FROM_FOUNDATION'
            ELSE 'PARTIAL_PRE_FOUNDATION'
        END AS baseline_completeness
    FROM eos_project_member AS member
), source AS (
    SELECT
        baseline.*,
        concat_ws(
            '/',
            'eos.project-membership-history.v1',
            baseline.tenant_id,
            baseline.project_membership_id::text,
            'v' || baseline.version::text,
            baseline.baseline_event_kind,
            baseline.member_role,
            baseline.status,
            baseline.baseline_effective_at::text
        ) AS baseline_source_event_id
    FROM baseline
), hashed AS (
    SELECT
        source.*,
        encode(
            sha256(convert_to(source.baseline_source_event_id, 'UTF8')),
            'hex'
        ) AS baseline_digest
    FROM source
)
INSERT INTO eos_project_membership_history (
    tenant_id,
    membership_history_id,
    project_membership_id,
    project_id,
    subject_id,
    event_kind,
    member_role,
    membership_status,
    source_version,
    membership_valid_from,
    membership_valid_to,
    effective_at,
    actor_subject_id,
    source_event_id,
    source_event_hash,
    correlation_id,
    causation_id,
    history_origin,
    history_completeness,
    recorded_at
)
SELECT
    hashed.tenant_id,
    (
        substr(hashed.baseline_digest, 1, 8) || '-' ||
        substr(hashed.baseline_digest, 9, 4) || '-' ||
        substr(hashed.baseline_digest, 13, 4) || '-' ||
        substr(hashed.baseline_digest, 17, 4) || '-' ||
        substr(hashed.baseline_digest, 21, 12)
    )::uuid,
    hashed.project_membership_id,
    hashed.project_id,
    hashed.subject_id,
    hashed.baseline_event_kind,
    hashed.member_role,
    hashed.status,
    hashed.version,
    hashed.valid_from,
    hashed.valid_to,
    hashed.baseline_effective_at,
    hashed.baseline_actor,
    hashed.baseline_source_event_id,
    'sha256:' || hashed.baseline_digest,
    hashed.baseline_source_event_id,
    hashed.baseline_source_event_id,
    'BACKFILL',
    hashed.baseline_completeness,
    COALESCE(hashed.updated_at, hashed.created_at)
FROM hashed
ON CONFLICT (tenant_id, project_membership_id, source_version) DO NOTHING;

CREATE OR REPLACE FUNCTION eos_guard_project_membership_history_immutable()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Project membership history is append-only'
        USING ERRCODE = '55000';
END;
$$;

DROP TRIGGER IF EXISTS trg_eos_project_membership_history_immutable
    ON eos_project_membership_history;
CREATE TRIGGER trg_eos_project_membership_history_immutable
BEFORE UPDATE OR DELETE ON eos_project_membership_history
FOR EACH ROW EXECUTE FUNCTION eos_guard_project_membership_history_immutable();

INSERT INTO schema_migrations (version, description)
VALUES (
    '2577_eos_project_membership_history',
    'Append-only Project membership history with deterministic baseline backfill'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
