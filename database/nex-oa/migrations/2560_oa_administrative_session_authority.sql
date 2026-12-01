BEGIN;

UPDATE oa_platform_grant
SET scope = CASE scope
        WHEN 'platform.tenant:read' THEN 'platform:tenant:read'
        WHEN 'platform.tenant:admin' THEN 'platform:tenant:admin'
        WHEN 'platform.identity:read' THEN 'platform:identity:read'
        WHEN 'platform.operations:observe' THEN 'platform:operations:observe'
        WHEN 'platform.operations:control' THEN 'platform:operations:control'
        WHEN 'platform.audit:read' THEN 'platform:audit:read'
        ELSE scope
    END,
    updated_at = now()
WHERE scope LIKE 'platform.%';

ALTER TABLE oa_platform_grant
    DROP CONSTRAINT IF EXISTS oa_platform_grant_scope_check;
ALTER TABLE oa_platform_grant
    DROP CONSTRAINT IF EXISTS ck_oa_platform_grant_scope;
ALTER TABLE oa_platform_grant
    ADD CONSTRAINT ck_oa_platform_grant_scope
    CHECK (scope IN (
        'platform:tenant:read',
        'platform:tenant:admin',
        'platform:identity:read',
        'platform:operations:observe',
        'platform:operations:control',
        'platform:audit:read'
    ));

UPDATE oa_tenant_memberships
SET scopes = (
    SELECT COALESCE(
        jsonb_agg(
            CASE value
                WHEN 'tenant.identity:read' THEN 'tenant:identity:read'
                WHEN 'tenant.identity:admin' THEN 'tenant:identity:admin'
                WHEN 'tenant.authorization:read' THEN 'tenant:authorization:read'
                WHEN 'tenant.authorization:admin' THEN 'tenant:authorization:admin'
                WHEN 'tenant.audit:read' THEN 'tenant:audit:read'
                WHEN 'tenant.operations:observe' THEN 'tenant:operations:observe'
                ELSE value
            END
            ORDER BY ordinal
        ),
        '[]'::jsonb
    )
    FROM jsonb_array_elements_text(oa_tenant_memberships.scopes)
         WITH ORDINALITY AS item(value, ordinal)
)
WHERE scopes::text LIKE '%tenant.%';

UPDATE oa_roles
SET scopes = (
    SELECT COALESCE(
        jsonb_agg(
            CASE value
                WHEN 'tenant.identity:read' THEN 'tenant:identity:read'
                WHEN 'tenant.identity:admin' THEN 'tenant:identity:admin'
                WHEN 'tenant.authorization:read' THEN 'tenant:authorization:read'
                WHEN 'tenant.authorization:admin' THEN 'tenant:authorization:admin'
                WHEN 'tenant.audit:read' THEN 'tenant:audit:read'
                WHEN 'tenant.operations:observe' THEN 'tenant:operations:observe'
                ELSE value
            END
            ORDER BY ordinal
        ),
        '[]'::jsonb
    )
    FROM jsonb_array_elements_text(oa_roles.scopes)
         WITH ORDINALITY AS item(value, ordinal)
)
WHERE scopes::text LIKE '%tenant.%';

INSERT INTO schema_migrations (version, description)
VALUES (
    '2560_oa_administrative_session_authority',
    'OA canonical administrative authority, effective session projection, and compatibility aliases'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
