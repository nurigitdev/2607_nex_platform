BEGIN;

ALTER TABLE oa_tenants
    ADD COLUMN IF NOT EXISTS lifecycle_state TEXT;
ALTER TABLE oa_tenants
    ADD COLUMN IF NOT EXISTS lifecycle_revision BIGINT;
ALTER TABLE oa_tenants
    ADD COLUMN IF NOT EXISTS activated_at TIMESTAMPTZ;
ALTER TABLE oa_tenants
    ADD COLUMN IF NOT EXISTS suspended_at TIMESTAMPTZ;
ALTER TABLE oa_tenants
    ADD COLUMN IF NOT EXISTS retired_at TIMESTAMPTZ;

UPDATE oa_tenants
SET lifecycle_state = CASE status
        WHEN 'ACTIVE' THEN 'ACTIVE'
        WHEN 'DISABLED' THEN 'SUSPENDED'
        ELSE 'RETIRED'
    END,
    lifecycle_revision = 1,
    activated_at = CASE WHEN status = 'ACTIVE' THEN created_at ELSE NULL END,
    suspended_at = CASE WHEN status = 'DISABLED' THEN updated_at ELSE NULL END,
    retired_at = CASE WHEN status = 'DELETED' THEN updated_at ELSE NULL END
WHERE lifecycle_state IS NULL OR lifecycle_revision IS NULL;

ALTER TABLE oa_tenants
    ALTER COLUMN lifecycle_state SET DEFAULT 'ACTIVE',
    ALTER COLUMN lifecycle_state SET NOT NULL,
    ALTER COLUMN lifecycle_revision SET DEFAULT 1,
    ALTER COLUMN lifecycle_revision SET NOT NULL;

ALTER TABLE oa_tenants
    DROP CONSTRAINT IF EXISTS ck_oa_tenant_lifecycle_state;
ALTER TABLE oa_tenants
    ADD CONSTRAINT ck_oa_tenant_lifecycle_state
    CHECK (lifecycle_state IN ('PROVISIONING', 'ACTIVE', 'SUSPENDED', 'RETIRED'));
ALTER TABLE oa_tenants
    DROP CONSTRAINT IF EXISTS ck_oa_tenant_lifecycle_revision;
ALTER TABLE oa_tenants
    ADD CONSTRAINT ck_oa_tenant_lifecycle_revision
    CHECK (lifecycle_revision > 0);

CREATE TABLE IF NOT EXISTS oa_platform_grant (
    grant_id TEXT PRIMARY KEY,
    grant_schema_version TEXT NOT NULL DEFAULT 'oa_platform_grant.v1'
        CHECK (grant_schema_version = 'oa_platform_grant.v1'),
    subject_tenant_id TEXT NOT NULL,
    subject_ref_type TEXT NOT NULL DEFAULT 'oa.user'
        CHECK (subject_ref_type = 'oa.user'),
    subject_id TEXT NOT NULL,
    scope TEXT NOT NULL
        CHECK (scope IN (
            'platform.tenant:read',
            'platform.tenant:admin',
            'platform.identity:read',
            'platform.operations:observe',
            'platform.operations:control',
            'platform.audit:read'
        )),
    status TEXT NOT NULL DEFAULT 'ACTIVE'
        CHECK (status IN ('ACTIVE', 'DISABLED')),
    revision BIGINT NOT NULL DEFAULT 1 CHECK (revision > 0),
    granted_by_actor_ref TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (subject_tenant_id, subject_id, scope),
    CONSTRAINT fk_oa_platform_grant_subject
        FOREIGN KEY (subject_tenant_id, subject_ref_type, subject_id)
        REFERENCES oa_subjects (tenant_id, subject_ref_type, subject_id)
);

CREATE TABLE IF NOT EXISTS oa_admin_event (
    event_id TEXT PRIMARY KEY,
    event_schema_version TEXT NOT NULL DEFAULT 'oa_admin_event.v1'
        CHECK (event_schema_version = 'oa_admin_event.v1'),
    command_id TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL,
    target_tenant_id TEXT,
    target_subject_id TEXT,
    previous_revision BIGINT NOT NULL CHECK (previous_revision >= 0),
    next_revision BIGINT NOT NULL CHECK (next_revision >= previous_revision),
    actor_ref TEXT NOT NULL,
    request_id TEXT NOT NULL,
    trace_id TEXT NOT NULL,
    payload_hash TEXT NOT NULL
        CHECK (payload_hash ~ '^sha256:[0-9a-f]{64}$'),
    details JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(details) = 'object'),
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_oa_platform_grant_subject
    ON oa_platform_grant (subject_tenant_id, subject_id, status);
CREATE INDEX IF NOT EXISTS ix_oa_platform_grant_scope
    ON oa_platform_grant (scope, status, updated_at DESC);
CREATE INDEX IF NOT EXISTS ix_oa_admin_event_tenant_time
    ON oa_admin_event (target_tenant_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS ix_oa_admin_event_actor_time
    ON oa_admin_event (actor_ref, occurred_at DESC);

INSERT INTO schema_migrations (version, description)
VALUES (
    '2559_oa_tenant_administration',
    'OA Tenant lifecycle, Platform authority, and administration audit foundation'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
