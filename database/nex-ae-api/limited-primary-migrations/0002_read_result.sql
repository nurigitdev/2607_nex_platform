CREATE TABLE ae_nsl_limited_read_result (
    realm TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    business_operation_id TEXT NOT NULL,
    owner_hash TEXT NOT NULL,
    job_hash TEXT NOT NULL,
    result_hash TEXT NOT NULL,
    body BYTEA NOT NULL,
    PRIMARY KEY(realm,tenant_id,business_operation_id),
    FOREIGN KEY(realm,tenant_id,business_operation_id) REFERENCES ae_nsl_limited_owner(realm,tenant_id,business_operation_id)
);
