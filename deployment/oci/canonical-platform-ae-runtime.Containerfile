# syntax=docker/dockerfile:1.7
ARG NEX_AE_BASE_RUNTIME_IMAGE
FROM ${NEX_AE_BASE_RUNTIME_IMAGE}

USER 0:0
COPY --chown=65532:65532 wheel/nex_skill_language-0.2.1-py3-none-any.whl /app/deployment/product/wheel/nex_skill_language-0.2.1-py3-none-any.whl
RUN python -m pip install --no-deps /app/deployment/product/wheel/nex_skill_language-0.2.1-py3-none-any.whl

COPY --chown=65532:65532 config /app/deployment/product/config
COPY --chown=65532:65532 repository /app/deployment/product/repository
COPY --chown=65532:65532 repository/contracts /app/contracts
COPY --chown=65532:65532 repository/domains/mybee/config /app/domains/mybee/config
COPY --chown=65532:65532 repository/domains/mybee/skills /app/domains/mybee/skills
RUN install -d -o 65532 -g 65532 -m 0700 /var/lib/nex-platform/ae-runtime/nsl

ENV NEX_AE_PRODUCT_RUNTIME_PROFILE=VERIFIED_PRODUCT_RELEASE \
    NEX_AE_PRODUCT_REPOSITORY_ROOT=/app/deployment/product/repository \
    NEX_AE_M1_REPOSITORY_ROOT=/app/deployment/product/repository \
    NEX_AE_M1_SIGNED_SKILL_LOCK=/app/deployment/product/repository/deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v15.json \
    NEX_AE_M1_SIGNED_PACKAGE_PATH=/app/deployment/product/repository/domains/mybee/skills/m1_checkpoint/mybee-w80-ca00yb-organization-reads.v10.nsp \
    NEX_AE_PRODUCT_RUNTIME_ADMISSION_PATH=/app/deployment/product/repository/deployment/locks/ae-mybee-m1-runtime-admission.v16.json \
    NEX_AE_PRODUCT_RUNTIME_ACTIVATION_PATH=/app/deployment/product/repository/deployment/locks/ae-mybee-m1-runtime-activation.v16.json \
    NEX_AE_PRODUCT_COORDINATOR_ACTIVATION_PATH=/app/deployment/product/repository/deployment/locks/ae-mybee-m1-product-coordinator-activation.v16.json \
    NEX_AE_PRODUCT_COORDINATOR_ROLLBACK_PATH=/app/deployment/product/repository/deployment/locks/ae-mybee-m1-product-coordinator-rollback.v16.json \
    NEX_AE_ACCOUNTING_ALLOCATION_COORDINATOR_ACTIVATION_PATH=/app/deployment/product/repository/deployment/locks/ae-accounting-allocation-product-coordinator-activation.v10.json \
    NEX_AE_ACCOUNTING_ALLOCATION_COORDINATOR_ROLLBACK_PATH=/app/deployment/product/repository/deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v10.json \
    NEX_AE_PRODUCT_TOOL_CATALOG_PATH=/app/deployment/product/repository/domains/mybee/skills/m1_checkpoint/tool_catalog.v8.json \
    NEX_AE_PRODUCT_RUNTIME_CONTEXT_PATH=/app/deployment/product/repository/domains/mybee/skills/m1_checkpoint/context.json \
    NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH=/app/deployment/product/repository/deployment/environments/ae-product-capability-registry.mybee-m1.v16.json \
    NEX_AE_PROJECT_AGENT_PROFILE_POLICY_PATH=/app/deployment/product/config/project-agent-profile-policy.v1.json \
    NEX_AE_NSL_WHEEL=/app/deployment/product/wheel/nex_skill_language-0.2.1-py3-none-any.whl \
    NEX_AE_AGENT_WORKER_NSL_WHEEL_LOCK=/app/deployment/product/repository/deployment/locks/nsl-v0.2.1-wheel.json \
    NEX_AE_NSL_PLATFORM_LOCK=/app/deployment/product/repository/deployment/locks/python-production.lock

USER 65532:65532
RUN python -c "import os; from pathlib import Path; names=('NEX_AE_M1_SIGNED_SKILL_LOCK','NEX_AE_M1_SIGNED_PACKAGE_PATH','NEX_AE_PRODUCT_RUNTIME_ADMISSION_PATH','NEX_AE_PRODUCT_RUNTIME_ACTIVATION_PATH','NEX_AE_PRODUCT_COORDINATOR_ACTIVATION_PATH','NEX_AE_PRODUCT_COORDINATOR_ROLLBACK_PATH','NEX_AE_ACCOUNTING_ALLOCATION_COORDINATOR_ACTIVATION_PATH','NEX_AE_ACCOUNTING_ALLOCATION_COORDINATOR_ROLLBACK_PATH','NEX_AE_PRODUCT_TOOL_CATALOG_PATH','NEX_AE_PRODUCT_RUNTIME_CONTEXT_PATH','NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH','NEX_AE_PROJECT_AGENT_PROFILE_POLICY_PATH','NEX_AE_NSL_WHEEL','NEX_AE_AGENT_WORKER_NSL_WHEEL_LOCK','NEX_AE_NSL_PLATFORM_LOCK'); assert all(Path(os.environ[name]).exists() for name in names)"
RUN python -c "import mybee_ax, nsl; from nex_ae_api.agent_runtime_process import build_source_check; from nex_ae_api.mybee_product_admission import require_mybee_product_package; assert nsl.__version__ == '0.2.1'; assert mybee_ax.PACKAGE_VERSION == '0.1.0'; assert require_mybee_product_package()['status'] == 'PASS'; assert build_source_check()['status'] == 'PASS'"
RUN python -c "import json, os; from pathlib import Path; from nex_ae_api.mybee_m1_skill_runtime import build_mybee_m1_runtime_admission; expected=json.loads(Path(os.environ['NEX_AE_PRODUCT_RUNTIME_ADMISSION_PATH']).read_text()); assert build_mybee_m1_runtime_admission(os.environ) == expected"
RUN python -c "import os; from nex_ae_api.accounting_allocation_product_coordinator import load_accounting_allocation_coordinator_activation; from nex_ae_api.product_capabilities import load_product_capability_registry; from nex_ae_api.product_coordinator_activation import load_product_coordinator_activation; registry=load_product_capability_registry(os.environ); load_product_coordinator_activation(product_capabilities=registry,environ=os.environ); load_accounting_allocation_coordinator_activation(product_capabilities=registry,environ=os.environ)"
