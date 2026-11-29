from __future__ import annotations

import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from nex_runtime import (
    DiagnosticEvidenceRecorder,
    ServiceLogEmitter,
    diagnostic_evidence_recorder_from_environment,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref

from nex_ae_api.agent_context import (
    SqlAlchemyAgentContextRepository,
    TrustedContextResolution,
    build_agent_context,
    runtime_policy_ref_from_compatibility_policy,
)
from nex_ae_api.agent_execution import (
    AgentExecutionAdmissionService,
    SqlAlchemyAgentExecutionRepository,
)
from nex_ae_api.agent_plans import SqlAlchemyAgentPlanRepository
from nex_ae_api.context_candidate_generation import (
    LiveContextCandidateService,
    context_candidate_hints,
)
from nex_ae_api.domain_intent_activators import DomainIntentActivatorRegistry
from nex_ae_api.executable_plans import (
    SqlAlchemyExecutablePlanRepository,
    compile_executable_plan,
)
from nex_ae_api.intent_candidate_generation import (
    LiveIntentCandidateService,
    resolve_intent_candidate,
)
from nex_ae_api.mo_generation_client import build_default_ae_mo_generation_client
from nex_ae_api.multi_step_engine import SqlAlchemyMultiStepEngine
from nex_ae_api.plan_candidate_generation import (
    LivePlanCandidateService,
    bind_plan_candidate,
)
from nex_ae_api.plan_candidate_profiles import (
    ProfileAwarePlanCandidateService,
    build_m1_plan_candidate_profile_registry,
)
from nex_ae_api.plan_validation import (
    SqlAlchemyPlanValidationRepository,
    validate_agent_plan,
)
from nex_ae_api.planning_capabilities import (
    DEFAULT_P5_CAPABILITIES,
    SqlAlchemyCapabilitySnapshotRepository,
    build_capability_snapshot,
)
from nex_ae_api.product_capabilities import (
    ProductCapabilityRegistry,
    load_product_capability_registry,
)
from nex_ae_api.product_capability_retirements import (
    ProductCapabilityRetirementProjection,
    load_product_capability_retirement_projection,
)
from nex_ae_api.product_domain_intent_activators import (
    build_active_product_domain_intent_activator_registry,
)
from nex_ae_api.product_planning_proposals import (
    ProductPlanningProposalError,
    build_product_planning_proposal,
)
from nex_ae_api.product_planning_runtime import ProductPlanningRuntimeError
from nex_ae_api.semantic_candidate_evidence import (
    InMemorySemanticCandidateStorage,
    SemanticCandidateEvidenceError,
    SemanticCandidateStorage,
    SqlAlchemySemanticCandidateEvidenceRepository,
    build_default_semantic_candidate_storage,
    build_semantic_candidate_evidence,
    build_semantic_candidate_payload,
    candidate_payload_metadata_from_evidence,
    validate_semantic_candidate_evidence,
)
from nex_ae_api.semantic_candidate_failures import (
    project_semantic_candidate_failure,
)
from nex_ae_api.semantic_candidates import (
    SemanticCalibrationRegistry,
    SemanticCandidateStageError,
)
from nex_ae_api.semantic_handoff_reuse import (
    SemanticHandoffReuseError,
    validate_semantic_reuse_decision,
)
from nex_ae_api.work_intent import (
    SqlAlchemyWorkIntentRepository,
    WorkIntentError,
    build_work_intent_from_claimed_work,
    build_work_intent_from_decision,
    planning_mode,
)

LOGGER = logging.getLogger(__name__)

_OPTIONAL_PRODUCT_FALLBACK_ERRORS = frozenset(
    {
        "PROVIDER_NOT_READY",
        "PROVIDER_TIMEOUT",
        "PROVIDER_RATE_LIMIT",
        "PROVIDER_SERVER_ERROR",
    }
)


@dataclass(frozen=True)
class SemanticCandidateAdmissionError(Exception):
    status_code: int
    error_code: str
    detail: str
    retryable: bool = False
    directive: str = "BLOCKED"
    semantic_stage: str | None = None
    retry_after_seconds: float | None = None

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class SemanticCandidateAdmissionRequest:
    tenant_id: str
    owner_subject_id: str
    profile_ref: str
    interaction_id: str
    workspace_id: str
    conversation_id: str
    correlation_id: str
    request_id: str
    trace_id: str
    user_prompt: str
    base_context: Mapping[str, Any]
    runtime_policy_ref: Mapping[str, Any]
    context_resolver: Any = field(repr=False)
    capability_snapshot: Mapping[str, Any] = field(repr=False)
    retrieval_enabled: bool = True
    authorized_resource_context_available: bool = True
    trusted_execution_mode: str | None = None
    causation_id: str | None = None
    planning_source_type: str = "IA_PROMPT"
    existing_execution_id: str | None = None
    agent_type: str = "IA"
    project_id: str | None = None
    source_ref: str | None = None
    planning_source: Mapping[str, Any] | None = field(default=None, repr=False)
    semantic_reuse_decision: Mapping[str, Any] | None = field(
        default=None, repr=False
    )
    reused_intent_evidence: Mapping[str, Any] | None = field(
        default=None, repr=False
    )
    reused_intent_candidate: Mapping[str, Any] | None = field(
        default=None, repr=False
    )
    reused_context_evidence: Mapping[str, Any] | None = field(
        default=None, repr=False
    )
    reused_context_candidate: Mapping[str, Any] | None = field(
        default=None, repr=False
    )
    progress_sink: Callable[[str, str], None] | None = field(
        default=None, repr=False
    )


@dataclass(frozen=True)
class SemanticStageProjection:
    semantic_stage: str
    candidate_id: str
    candidate_hash: str
    directive: str
    validation_outcome: str
    prompt_template_version_id: str
    model_profile: str
    model_ref: str
    resumed: bool

    def to_wire(self) -> dict[str, Any]:
        return {
            "semantic_stage": self.semantic_stage,
            "candidate_id": self.candidate_id,
            "candidate_hash": self.candidate_hash,
            "directive": self.directive,
            "validation_outcome": self.validation_outcome,
            "prompt_template_version_id": self.prompt_template_version_id,
            "model_profile": self.model_profile,
            "model_ref": self.model_ref,
            "resumed": self.resumed,
        }


@dataclass(frozen=True)
class SemanticCandidateAdmissionResult:
    mode: str
    status: str
    directive: str
    agent_execution_id: str | None
    work_intent_id: str | None = None
    agent_context_id: str | None = None
    agent_plan_id: str | None = None
    validation_result_id: str | None = None
    validation_status: str | None = None
    executable_plan_id: str | None = None
    executable_plan_hash: str | None = None
    product_planning_admission: Mapping[str, Any] | None = None
    stages: tuple[SemanticStageProjection, ...] = ()
    shadow_error_code: str | None = None

    def to_wire(self) -> dict[str, Any]:
        return {
            "schema_version": "p65.deterministic_candidate_admission.v1",
            "mode": self.mode,
            "status": self.status,
            "directive": self.directive,
            "agent_execution_id": self.agent_execution_id,
            "work_intent_id": self.work_intent_id,
            "agent_context_id": self.agent_context_id,
            "agent_plan_id": self.agent_plan_id,
            "validation_result_id": self.validation_result_id,
            "validation_status": self.validation_status,
            "executable_plan_id": self.executable_plan_id,
            "executable_plan_hash": self.executable_plan_hash,
            "product_planning_admission": (
                None
                if self.product_planning_admission is None
                else dict(self.product_planning_admission)
            ),
            "stages": [stage.to_wire() for stage in self.stages],
            "shadow_error_code": self.shadow_error_code,
            "raw_prompt_included": False,
            "candidate_payload_included": False,
            "provider_endpoint_included": False,
            "secret_included": False,
        }


@dataclass(frozen=True)
class SemanticCandidateAdmissionRuntime:
    mode: str
    available: bool
    service: DeterministicCandidateAdmissionService | None
    unavailable_reason: str | None = None
    scheduler: SqlAlchemyMultiStepEngine | None = field(default=None, repr=False)

    def admit_chat(
        self,
        *,
        payload: Mapping[str, Any],
        runtime_policy: Mapping[str, Any],
        retrieval_package: Mapping[str, Any] | None,
        request_id: str,
        trace_id: str,
        progress_sink: Callable[[str, str], None] | None = None,
    ) -> SemanticCandidateAdmissionResult:
        if self.mode == "disabled":
            return SemanticCandidateAdmissionResult(
                mode="disabled",
                status="DISABLED",
                directive="USE_COMPATIBILITY_PATH",
                agent_execution_id=None,
            )
        if not self.available or self.service is None:
            raise _error(
                503,
                "SEMANTIC_ADMISSION_NOT_READY",
                "AE semantic candidate admission is not ready.",
                True,
            )
        tenant_id = _request_text(payload, "tenant_id", 128)
        owner_subject_id = _request_text(payload, "owner_user_id", 200)
        interaction_id = _request_text(payload, "interaction_id", 64)
        workspace_id = _request_text(payload, "workspace_id", 64)
        conversation_id = _request_text(payload, "conversation_id", 64)
        user_prompt = _request_text(payload, "user_message", 65_536)
        snapshot = self.service.capabilities.get_latest(tenant_id=tenant_id)
        if snapshot is None:
            product_capabilities = getattr(
                self.service,
                "product_capability_registry",
                ProductCapabilityRegistry(),
            )
            snapshot = build_capability_snapshot(
                tenant_id=tenant_id,
                capability_snapshot_id=str(
                    uuid5(
                        NAMESPACE_URL,
                        f"nex:p65:capability-snapshot:{tenant_id}:1",
                    )
                ),
                snapshot_version=1,
                created_at=_timestamp(self.service.clock()),
                capabilities=product_capabilities.merge_capabilities(
                    DEFAULT_P5_CAPABILITIES
                ),
            )
        resolver = _ChatTrustedContextResolver(
            tenant_id=tenant_id,
            owner_subject_id=owner_subject_id,
            interaction_id=interaction_id,
            user_prompt=user_prompt,
            retrieval_package=retrieval_package,
            as_of=_timestamp(self.service.clock()),
        )
        result = self.service.admit_and_compile(
            SemanticCandidateAdmissionRequest(
                tenant_id=tenant_id,
                owner_subject_id=owner_subject_id,
                profile_ref="urn:nex:agent-profile:ia:default:v1",
                interaction_id=interaction_id,
                workspace_id=workspace_id,
                conversation_id=conversation_id,
                correlation_id=f"p65:{trace_id}",
                request_id=request_id,
                trace_id=trace_id,
                user_prompt=user_prompt,
                base_context={
                    "interaction_text": user_prompt,
                    "conversation_summary": _optional_request_text(
                        payload.get("conversation_summary"), 16_384
                    ),
                    "resource_label_hints": _resource_label_hints(retrieval_package),
                },
                runtime_policy_ref=runtime_policy_ref_from_compatibility_policy(
                    runtime_policy
                ),
                context_resolver=resolver,
                capability_snapshot=snapshot,
                retrieval_enabled=bool(
                    runtime_policy.get("intent_decision", {}).get(
                        "retrieval_required", False
                    )
                ),
                authorized_resource_context_available=(
                    retrieval_package is not None
                    and retrieval_package.get("status") != "NO_ANSWER"
                ),
                trusted_execution_mode=runtime_policy.get("intent_decision", {}).get(
                    "execution_mode"
                ),
                progress_sink=progress_sink,
            )
        )
        if (
            self.mode == "required"
            and result.status == "COMPILED"
            and result.agent_execution_id is not None
            and self.scheduler is not None
        ):
            self.scheduler.schedule_next(
                tenant_id=tenant_id,
                execution_id=result.agent_execution_id,
                now=_timestamp(self.service.clock()),
            )
        return result


@dataclass(frozen=True)
class DeterministicCandidateAdmissionService:
    mode: str
    admission: AgentExecutionAdmissionService = field(repr=False)
    intent_stage: LiveIntentCandidateService = field(repr=False)
    context_stage: LiveContextCandidateService = field(repr=False)
    plan_stage: LivePlanCandidateService = field(repr=False)
    evidence: SqlAlchemySemanticCandidateEvidenceRepository = field(repr=False)
    candidate_storage: SemanticCandidateStorage = field(repr=False)
    work_intents: Any = field(repr=False)
    contexts: Any = field(repr=False)
    capabilities: Any = field(repr=False)
    plans: Any = field(repr=False)
    validations: Any = field(repr=False)
    executable_plans: Any = field(repr=False)
    executions: Any = field(repr=False)
    domain_intent_activator_registry: DomainIntentActivatorRegistry = field(
        default_factory=DomainIntentActivatorRegistry, repr=False
    )
    product_capability_registry: ProductCapabilityRegistry = field(
        default_factory=ProductCapabilityRegistry, repr=False
    )
    product_capability_retirements: ProductCapabilityRetirementProjection = field(
        default_factory=ProductCapabilityRetirementProjection, repr=False
    )
    product_planning_router: Any | None = field(default=None, repr=False)
    diagnostic_evidence: DiagnosticEvidenceRecorder | None = field(
        default=None, repr=False
    )
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC), repr=False)

    def __post_init__(self) -> None:
        if self.mode not in {"disabled", "shadow", "required"}:
            raise _error(
                500, "SEMANTIC_ADMISSION_MODE_INVALID", "Planning mode is invalid."
            )

    def admit_and_compile(
        self, request: SemanticCandidateAdmissionRequest
    ) -> SemanticCandidateAdmissionResult:
        self._emit_diagnostic(
            "semantic.admission.requested",
            request,
            payload={
                "raw_prompt": request.user_prompt,
                "base_context": request.base_context,
                "runtime_policy_ref": request.runtime_policy_ref,
                "planning_source_type": request.planning_source_type,
                "planning_source": request.planning_source,
                "capability_snapshot": request.capability_snapshot,
                "semantic_reuse_decision": request.semantic_reuse_decision,
            },
        )
        if self.mode == "disabled":
            return SemanticCandidateAdmissionResult(
                mode="disabled",
                status="DISABLED",
                directive="USE_COMPATIBILITY_PATH",
                agent_execution_id=None,
            )
        if request.planning_source_type == "IA_PROMPT":
            admitted = self.admission.admit_prompt(
                tenant_id=request.tenant_id,
                principal_id=request.owner_subject_id,
                profile_ref=request.profile_ref,
                trigger_id=request.interaction_id,
                interaction_id=request.interaction_id,
                workspace_id=request.workspace_id,
                conversation_id=request.conversation_id,
                correlation_id=request.correlation_id,
                causation_id=request.causation_id,
                project_id=None,
            )
            execution = admitted.execution
            if execution is None:
                return SemanticCandidateAdmissionResult(
                    mode=self.mode,
                    status="SHADOW_SKIPPED",
                    directive="USE_COMPATIBILITY_PATH",
                    agent_execution_id=None,
                    shadow_error_code=admitted.shadow_error_code,
                )
        elif request.planning_source_type == "CLAIMED_WORKITEM":
            execution = self.executions.get(
                request.tenant_id,
                _request_text_value(
                    "existing_execution_id", request.existing_execution_id, 64
                ),
            )
            _require_claimed_execution(execution, request)
        else:
            raise _error(
                422,
                "PLANNING_SOURCE_UNSUPPORTED",
                "Planning source type is unsupported.",
            )
        execution_id = str(execution["agent_execution_id"])
        source_ref = (
            f"AE:INTERACTION:{request.interaction_id}"
            if request.planning_source_type == "IA_PROMPT"
            else f"WC:WORK_ITEM:{request.source_ref}"
        )
        now = _timestamp(self.clock())
        ids = _AdmissionIds(execution_id)
        stages: list[SemanticStageProjection] = []
        reuse = _semantic_reuse_inputs(request)
        if reuse is not None:
            _emit_progress(request, "INTENT", "STARTED")
            intent_evidence = reuse["intent_evidence"]
            intent_candidate = reuse["intent_candidate"]
            intent_result = None
            resumed = True
            _emit_progress(request, "INTENT", "COMPLETED")
        else:
            intent_evidence, intent_candidate, intent_result, resumed = self._stage(
                request=request,
                execution_id=execution_id,
                semantic_stage="INTENT",
                candidate_id=ids.candidate("INTENT"),
                invoke=lambda: self.intent_stage.generate_and_resolve(
                    user_prompt=request.user_prompt,
                    execution_id=execution_id,
                    source_ref=source_ref,
                    actor_ref=f"OA:SUBJECT:{request.owner_subject_id}",
                    received_at=str(execution["received_at"]),
                    request_id=request.request_id,
                    trace_id=request.trace_id,
                    planning_mode=self.mode,
                    retrieval_enabled=request.retrieval_enabled,
                    authorized_resource_context_available=(
                        request.authorized_resource_context_available
                    ),
                    trusted_execution_mode=request.trusted_execution_mode,
                    work_intent_id=ids.work_intent,
                    materialize_work_intent=(
                        request.planning_source_type != "CLAIMED_WORKITEM"
                    ),
                ),
                now=now,
            )
        stages.append(_stage_projection(intent_evidence, resumed=resumed))
        if intent_evidence["directive"] != "CONTINUE":
            return _stopped(self.mode, execution_id, stages)
        work_intent = self.work_intents.get(
            tenant_id=request.tenant_id, work_intent_id=ids.work_intent
        )
        persisted_work_intent = work_intent is not None
        try:
            if not persisted_work_intent:
                if request.planning_source_type == "CLAIMED_WORKITEM":
                    intent_decision = resolve_intent_candidate(
                        intent_candidate,
                        trusted_execution_mode=request.trusted_execution_mode,
                        retrieval_enabled=request.retrieval_enabled,
                    )
                    work_intent = build_work_intent_from_claimed_work(
                        execution_id=execution_id,
                        actor_ref=f"OA:SUBJECT:{request.owner_subject_id}",
                        received_at=str(execution["received_at"]),
                        planning_source=request.planning_source or {},
                        intent_decision=intent_decision,
                        input_context_hash=intent_evidence["input_context_hash"],
                        work_intent_id=ids.work_intent,
                        prompt_provenance=_work_intent_provenance(intent_evidence),
                    )
                elif (
                    intent_result is not None and intent_result.work_intent is not None
                ):
                    work_intent = dict(intent_result.work_intent)
                else:
                    intent_decision = resolve_intent_candidate(
                        intent_candidate,
                        trusted_execution_mode=request.trusted_execution_mode,
                        retrieval_enabled=request.retrieval_enabled,
                    )
                    work_intent = build_work_intent_from_decision(
                        execution_id=execution_id,
                        source_ref=source_ref,
                        actor_ref=f"OA:SUBJECT:{request.owner_subject_id}",
                        received_at=str(execution["received_at"]),
                        intent_decision=intent_decision,
                        input_context_hash=intent_evidence["input_context_hash"],
                        work_intent_id=ids.work_intent,
                        prompt_provenance=_work_intent_provenance(intent_evidence),
                        intent_candidate=intent_candidate,
                        intent_candidate_hash=str(intent_evidence["candidate_hash"]),
                    )
        except WorkIntentError as exc:
            raise SemanticCandidateAdmissionError(
                status_code=503 if exc.retryable else 422,
                error_code=exc.error_code,
                detail=exc.detail,
                retryable=exc.retryable,
                semantic_stage="INTENT",
            ) from exc
        assert work_intent is not None
        context_resolver = request.context_resolver
        registration = self.domain_intent_activator_registry.resolve(
            str(work_intent.get("intent_label") or ""), required=False
        )
        if registration is not None:
            try:
                activated = registration.activator.activate(
                    candidate=intent_candidate,
                    work_intent=work_intent,
                    tenant_id=request.tenant_id,
                    principal_id=request.owner_subject_id,
                    resolved_at=now,
                )
                activated_work_intent = dict(activated.work_intent)
                context_resolver = activated.context_resolver
            except Exception as exc:
                user_safe = bool(getattr(exc, "user_safe", False))
                raise SemanticCandidateAdmissionError(
                    status_code=503 if bool(getattr(exc, "retryable", False)) else 422,
                    error_code=str(
                        getattr(exc, "error_code", "DOMAIN_INTENT_ACTIVATION_FAILED")
                    ),
                    detail=(
                        str(getattr(exc, "detail", ""))
                        if user_safe
                        else "The admitted intent could not be deterministically activated."
                    ),
                    retryable=bool(getattr(exc, "retryable", False)),
                    directive=(
                        "CLARIFICATION_REQUIRED" if user_safe else "BLOCKED"
                    ),
                    semantic_stage="INTENT",
                ) from exc
            if persisted_work_intent and activated_work_intent != work_intent:
                raise _error(
                    409,
                    "DOMAIN_INTENT_ACTIVATION_DRIFT",
                    "Persisted domain intent activation does not match replay.",
                )
            work_intent = activated_work_intent
        if not persisted_work_intent:
            work_intent = self.work_intents.save(
                tenant_id=request.tenant_id,
                work_intent=work_intent,
                created_at=now,
            )
        self._emit_diagnostic(
            "semantic.work_intent.admitted",
            request,
            agent_execution_id=execution_id,
            payload={
                "raw_prompt": request.user_prompt,
                "work_intent": work_intent,
                "intent_candidate": intent_candidate,
            },
        )

        if reuse is not None and reuse["decision"]["decision"] == (
            "REUSE_INTENT_REBUILD_CONTEXT"
        ):
            _emit_progress(request, "CONTEXT", "STARTED")
            context_evidence = reuse["context_evidence"]
            context_candidate = reuse["context_candidate"]
            context_result = None
            resumed = True
            _emit_progress(request, "CONTEXT", "COMPLETED")
        else:
            context_evidence, context_candidate, context_result, resumed = self._stage(
                request=request,
                execution_id=execution_id,
                semantic_stage="CONTEXT",
                candidate_id=ids.candidate("CONTEXT"),
                invoke=lambda: self.context_stage.generate_and_resolve(
                    work_intent=work_intent,
                    base_context=request.base_context,
                    tenant_id=request.tenant_id,
                    principal_id=request.owner_subject_id,
                    agent_id=str(execution["agent_id"]),
                    execution_id=execution_id,
                    workspace_id=request.workspace_id,
                    conversation_id=request.conversation_id,
                    interaction_id=request.interaction_id,
                    agent_type=request.agent_type,
                    source_type=request.planning_source_type,
                    source_ref=request.source_ref,
                    runtime_policy_ref=request.runtime_policy_ref,
                    resolver=context_resolver,
                    request_id=request.request_id,
                    trace_id=request.trace_id,
                    planning_mode=self.mode,
                    context_id=ids.context,
                    built_at=now,
                ),
                now=now,
            )
        stages.append(_stage_projection(context_evidence, resumed=resumed))
        if context_evidence["directive"] != "CONTINUE":
            return _stopped(
                self.mode, execution_id, stages, work_intent_id=ids.work_intent
            )
        agent_context = self.contexts.get(
            tenant_id=request.tenant_id, context_id=ids.context
        )
        if agent_context is None:
            if context_result is not None and context_result.agent_context is not None:
                agent_context = dict(context_result.agent_context)
            else:
                agent_context = build_agent_context(
                    tenant_id=request.tenant_id,
                    principal_id=request.owner_subject_id,
                    agent_id=str(execution["agent_id"]),
                    execution_id=execution_id,
                    workspace_id=request.workspace_id,
                    conversation_id=request.conversation_id,
                    interaction_id=request.interaction_id,
                    agent_type=request.agent_type,
                    source_type=request.planning_source_type,
                    source_ref=request.source_ref,
                    work_intent=work_intent,
                    runtime_policy_ref=request.runtime_policy_ref,
                    resolver=context_resolver,
                    candidate_hints=context_candidate_hints(
                        context_candidate,
                        candidate_hash=context_evidence["candidate_hash"],
                    ),
                    context_id=ids.context,
                    built_at=context_evidence["created_at"],
                )
            agent_context = self.contexts.save(
                tenant_id=request.tenant_id, agent_context=agent_context
            )

        capability_snapshot = self.capabilities.save(request.capability_snapshot)
        if self.product_planning_router is not None:
            try:
                product_registration = (
                    self.product_planning_router.resolve_registration(
                        work_intent=work_intent,
                        capability_snapshot=capability_snapshot,
                        planning_source_type=request.planning_source_type,
                    )
                )
                execution_projection = {
                    **execution,
                    "execution_id": execution_id,
                }
                product_replay = (
                    self.product_planning_router.replay_if_registered(
                        work_intent=work_intent,
                        agent_context=agent_context,
                        capability_snapshot=capability_snapshot,
                        execution=execution_projection,
                        planning_source_type=request.planning_source_type,
                    )
                    if product_registration is not None
                    else None
                )
                if product_replay is not None:
                    return SemanticCandidateAdmissionResult(
                        mode=self.mode,
                        status="PRODUCT_COORDINATION_STARTED",
                        directive="WAIT_FOR_PRODUCT_COORDINATION",
                        agent_execution_id=execution_id,
                        work_intent_id=ids.work_intent,
                        agent_context_id=ids.context,
                        product_planning_admission=product_replay,
                        stages=tuple(stages),
                    )
                planning_proposal = None
                planning_fallback_ref = None
                if (
                    product_registration is not None
                    and product_registration.planning_policy.mode
                    != "DETERMINISTIC_ONLY"
                ):
                    try:
                        (
                            plan_evidence,
                            plan_candidate,
                            _plan_result,
                            resumed,
                        ) = self._stage(
                            request=request,
                            execution_id=execution_id,
                            semantic_stage="PLAN",
                            candidate_id=ids.candidate("PLAN"),
                            invoke=lambda: self.plan_stage.generate_proposal(
                                work_intent=work_intent,
                                agent_context=agent_context,
                                capability_snapshot=capability_snapshot,
                                request_id=request.request_id,
                                trace_id=request.trace_id,
                                planning_mode=self.mode,
                                **_plan_profile_context(
                                    plan_stage=self.plan_stage,
                                    request=request,
                                    planning_purpose="PRODUCT_PREPARATION",
                                ),
                            ),
                            now=now,
                        )
                    except SemanticCandidateAdmissionError as exc:
                        if not _is_optional_product_fallback(
                            exc,
                            mode=product_registration.planning_policy.mode,
                        ):
                            raise
                        planning_fallback_ref = (
                            product_registration.planning_policy.deterministic_fallback_ref
                        )
                    else:
                        stages.append(_stage_projection(plan_evidence, resumed=resumed))
                        if plan_evidence["directive"] == "CONTINUE":
                            planning_proposal = build_product_planning_proposal(
                                evidence=plan_evidence,
                                candidate=plan_candidate,
                                work_intent=work_intent,
                                agent_context=agent_context,
                                registration=product_registration,
                                admitted_capability_ids=tuple(
                                    binding.capability_id
                                    for binding in (
                                        product_registration.required_capabilities
                                    )
                                ),
                            )
                        else:
                            return _stopped(
                                self.mode,
                                execution_id,
                                stages,
                                work_intent_id=ids.work_intent,
                                agent_context_id=ids.context,
                            )
                product_admission = self.product_planning_router.begin_if_registered(
                    work_intent=work_intent,
                    agent_context=agent_context,
                    capability_snapshot=capability_snapshot,
                    execution=execution_projection,
                    planning_source_type=request.planning_source_type,
                    planning_proposal=planning_proposal,
                    planning_fallback_ref=planning_fallback_ref,
                )
            except ProductPlanningProposalError as exc:
                raise SemanticCandidateAdmissionError(
                    409,
                    exc.error_code,
                    exc.detail,
                    False,
                    semantic_stage="PLAN",
                ) from exc
            except ProductPlanningRuntimeError as exc:
                status_code = 503 if exc.retryable else 409
                raise SemanticCandidateAdmissionError(
                    status_code,
                    exc.error_code,
                    exc.detail,
                    exc.retryable,
                    semantic_stage="PLAN",
                ) from exc
            if product_admission is not None:
                return SemanticCandidateAdmissionResult(
                    mode=self.mode,
                    status="PRODUCT_COORDINATION_STARTED",
                    directive="WAIT_FOR_PRODUCT_COORDINATION",
                    agent_execution_id=execution_id,
                    work_intent_id=ids.work_intent,
                    agent_context_id=ids.context,
                    product_planning_admission=product_admission,
                    stages=tuple(stages),
                )
        plan_evidence, plan_candidate, plan_result, resumed = self._stage(
            request=request,
            execution_id=execution_id,
            semantic_stage="PLAN",
            candidate_id=ids.candidate("PLAN"),
            invoke=lambda: self.plan_stage.generate_and_bind(
                work_intent=work_intent,
                agent_context=agent_context,
                capability_snapshot=capability_snapshot,
                request_id=request.request_id,
                trace_id=request.trace_id,
                planning_mode=self.mode,
                agent_plan_id=ids.plan,
                **_plan_profile_context(
                    plan_stage=self.plan_stage,
                    request=request,
                    planning_purpose=_planning_purpose(
                        request=request,
                        work_intent=work_intent,
                        plan_stage=self.plan_stage,
                    ),
                ),
            ),
            now=now,
        )
        stages.append(_stage_projection(plan_evidence, resumed=resumed))
        if plan_evidence["directive"] != "CONTINUE":
            return _stopped(
                self.mode,
                execution_id,
                stages,
                work_intent_id=ids.work_intent,
                agent_context_id=ids.context,
            )
        agent_plan = self.plans.get(tenant_id=request.tenant_id, agent_plan_id=ids.plan)
        if agent_plan is None:
            if plan_result is not None and plan_result.agent_plan is not None:
                agent_plan = dict(plan_result.agent_plan)
            else:
                agent_plan = bind_plan_candidate(
                    candidate=plan_candidate,
                    candidate_hash=plan_evidence["candidate_hash"],
                    work_intent=work_intent,
                    agent_context=agent_context,
                    capability_snapshot=capability_snapshot,
                    prompt_provenance=_prompt_provenance(plan_evidence),
                    model_provenance=_model_provenance(plan_evidence),
                    agent_plan_id=ids.plan,
                )
            agent_plan = self.plans.save(
                tenant_id=request.tenant_id,
                agent_plan=agent_plan,
                created_at=now,
            )

        validation = self.validations.get(
            tenant_id=request.tenant_id,
            validation_result_id=ids.validation,
        )
        if validation is None:
            validation = validate_agent_plan(
                agent_plan=agent_plan,
                work_intent=work_intent,
                agent_context=agent_context,
                capability_snapshot=capability_snapshot,
                validation_result_id=ids.validation,
                validated_at=now,
            )
            current_execution = self.executions.get(request.tenant_id, execution_id)
            if current_execution is None:
                raise _error(
                    409,
                    "AGENT_EXECUTION_NOT_FOUND",
                    "AgentExecution disappeared before deterministic validation.",
                )
            validation = self.validations.save_and_apply_runtime(
                tenant_id=request.tenant_id,
                result=validation,
                expected_execution_version=int(current_execution["version"]),
            )
        if validation["status"] != "VALID":
            self._emit_diagnostic(
                "semantic.plan.validation_blocked",
                request,
                agent_execution_id=execution_id,
                payload={
                    "raw_prompt": request.user_prompt,
                    "plan_candidate": plan_candidate,
                    "agent_plan": agent_plan,
                    "validation_result": validation,
                },
            )
            return SemanticCandidateAdmissionResult(
                mode=self.mode,
                status="VALIDATION_BLOCKED",
                directive=str(validation["runtime_directive"]),
                agent_execution_id=execution_id,
                work_intent_id=ids.work_intent,
                agent_context_id=ids.context,
                agent_plan_id=ids.plan,
                validation_result_id=ids.validation,
                validation_status=str(validation["status"]),
                stages=tuple(stages),
            )

        executable_plan = self.executable_plans.get(
            tenant_id=request.tenant_id,
            executable_plan_id=ids.executable_plan,
        )
        if executable_plan is None:
            executable_plan = compile_executable_plan(
                agent_plan=agent_plan,
                validation_result=validation,
                agent_context=agent_context,
                capability_snapshot=capability_snapshot,
                executable_plan_id=ids.executable_plan,
                compiled_at=now,
                id_factory=ids.compiled_step_factory(),
            )
            executable_plan = self.executable_plans.save(
                tenant_id=request.tenant_id,
                executable_plan=executable_plan,
            )
        self._emit_diagnostic(
            "semantic.executable_plan.compiled",
            request,
            agent_execution_id=execution_id,
            payload={
                "raw_prompt": request.user_prompt,
                "work_intent": work_intent,
                "agent_context": agent_context,
                "capability_snapshot": capability_snapshot,
                "plan_candidate": plan_candidate,
                "agent_plan": agent_plan,
                "validation_result": validation,
                "executable_plan": executable_plan,
            },
        )
        return SemanticCandidateAdmissionResult(
            mode=self.mode,
            status="COMPILED",
            directive="ACCEPT_RUNTIME_WORK",
            agent_execution_id=execution_id,
            work_intent_id=ids.work_intent,
            agent_context_id=ids.context,
            agent_plan_id=ids.plan,
            validation_result_id=ids.validation,
            validation_status=str(validation["status"]),
            executable_plan_id=ids.executable_plan,
            executable_plan_hash=str(executable_plan["executable_plan_hash"]),
            stages=tuple(stages),
        )

    def _stage(
        self,
        *,
        request: SemanticCandidateAdmissionRequest,
        execution_id: str,
        semantic_stage: str,
        candidate_id: str,
        invoke: Callable[[], Any],
        now: str,
    ) -> tuple[dict[str, Any], dict[str, Any], Any | None, bool]:
        _emit_progress(request, semantic_stage, "STARTED")
        existing = self.evidence.get(
            tenant_id=request.tenant_id, candidate_id=candidate_id
        )
        if existing is not None:
            _require_stage_lineage(
                existing,
                request=request,
                execution_id=execution_id,
                semantic_stage=semantic_stage,
            )
            candidate = self.candidate_storage.load(
                candidate_payload_metadata_from_evidence(existing),
                tenant_id=request.tenant_id,
                owner_subject_id=request.owner_subject_id,
            )
            if candidate is None:
                raise _error(
                    409,
                    "CANDIDATE_PAYLOAD_MISSING",
                    "Persisted candidate evidence has no private payload.",
                )
            self._emit_diagnostic(
                "semantic.candidate.replayed",
                request,
                agent_execution_id=execution_id,
                payload={
                    "semantic_stage": semantic_stage,
                    "candidate": candidate,
                    "candidate_evidence": existing,
                },
            )
            _emit_progress(request, semantic_stage, "COMPLETED")
            return existing, candidate, None, True

        try:
            result = invoke()
            if semantic_stage == "INTENT":
                intent_label = result.candidate.get("intent_label")
                if self.product_capability_retirements.is_new_selection_denied(
                    intent_label
                ):
                    raise SemanticCandidateStageError(
                        422,
                        "CANDIDATE_CAPABILITY_RETIRED",
                        "The requested product capability is retired from new selection.",
                    )
            if result.admission_policy_ref is None:
                raise _error(
                    503,
                    "SEMANTIC_CALIBRATION_REQUIRED",
                    "Durable semantic admission needs an exact calibration policy.",
                )
            payload = build_semantic_candidate_payload(
                candidate_id=candidate_id, candidate=result.candidate
            )
            if f"sha256:{payload['content_sha256']}" != result.candidate_hash:
                raise _error(
                    409,
                    "CANDIDATE_HASH_MISMATCH",
                    "Semantic stage candidate hash does not match its payload.",
                )
            saved_ref = self.candidate_storage.save(
                payload,
                tenant_id=request.tenant_id,
                owner_subject_id=request.owner_subject_id,
            )
            if saved_ref != payload["storage_ref"]:
                raise _error(
                    409,
                    "CANDIDATE_STORAGE_REF_MISMATCH",
                    "Semantic candidate storage returned an inconsistent reference.",
                )
            evidence = build_semantic_candidate_evidence(
                tenant_id=request.tenant_id,
                owner_subject_id=request.owner_subject_id,
                candidate_id=candidate_id,
                execution_id=execution_id,
                semantic_stage=semantic_stage,
                candidate_revision=1,
                candidate_payload=payload,
                provider_output_sha256=result.provider_output_sha256,
                input_context_hash=result.input_context_hash,
                prompt_provenance=result.prompt_provenance,
                model_provenance=result.model_provenance,
                request_id=request.request_id,
                trace_id=request.trace_id,
                admission_policy_ref=result.admission_policy_ref,
                directive=result.directive,
                failure_code=result.failure_code,
                created_at=now,
            )
            saved = self.evidence.save(evidence)
            self._emit_diagnostic(
                "semantic.candidate.admitted",
                request,
                agent_execution_id=execution_id,
                payload={
                    "semantic_stage": semantic_stage,
                    "candidate": result.candidate,
                    "candidate_evidence": saved,
                    "provider_output_sha256": result.provider_output_sha256,
                    "prompt_provenance": result.prompt_provenance,
                    "model_provenance": result.model_provenance,
                },
            )
            _emit_progress(request, semantic_stage, "COMPLETED")
        except Exception as exc:
            _emit_progress(request, semantic_stage, "FAILED")
            failure = project_semantic_candidate_failure(
                exc, semantic_stage=semantic_stage
            )
            if failure is None:
                raise
            self._emit_diagnostic(
                "semantic.candidate.rejected",
                request,
                agent_execution_id=execution_id,
                payload={
                    "semantic_stage": semantic_stage,
                    "exception_type": type(exc).__name__,
                    "error_code": failure.error_code,
                    "detail": failure.detail,
                    "retryable": failure.retryable,
                },
            )
            diagnostic_code = getattr(exc, "diagnostic_code", None)
            if isinstance(diagnostic_code, str):
                LOGGER.warning(
                    "Semantic candidate stage rejected; exception_type=%s "
                    "error_code=%s diagnostic_code=%s semantic_stage=%s",
                    type(exc).__name__,
                    failure.error_code,
                    diagnostic_code,
                    semantic_stage,
                )
            raise SemanticCandidateAdmissionError(
                status_code=failure.status_code,
                error_code=failure.error_code,
                detail=failure.detail,
                retryable=failure.retryable,
                directive=failure.directive,
                semantic_stage=failure.semantic_stage,
                retry_after_seconds=failure.retry_after_seconds,
            ) from exc
        return saved, dict(result.candidate), result, False

    def _emit_diagnostic(
        self,
        event_type: str,
        request: SemanticCandidateAdmissionRequest,
        *,
        payload: Mapping[str, Any],
        agent_execution_id: str | None = None,
    ) -> None:
        if self.diagnostic_evidence is None:
            return
        self.diagnostic_evidence.emit(
            event_type,
            payload,
            trace_id=request.trace_id,
            request_id=request.request_id,
            interaction_id=request.interaction_id,
            agent_execution_id=agent_execution_id,
        )


def _emit_progress(
    request: SemanticCandidateAdmissionRequest,
    semantic_stage: str,
    state: str,
) -> None:
    if request.progress_sink is not None:
        request.progress_sink(semantic_stage, state)


@dataclass(frozen=True)
class _AdmissionIds:
    execution_id: str

    @property
    def work_intent(self) -> str:
        return self._id("work-intent")

    @property
    def context(self) -> str:
        return self._id("agent-context")

    @property
    def plan(self) -> str:
        return self._id("agent-plan")

    @property
    def validation(self) -> str:
        return self._id("plan-validation")

    @property
    def executable_plan(self) -> str:
        return self._id("executable-plan")

    def candidate(self, semantic_stage: str) -> str:
        return self._id(f"candidate:{semantic_stage.lower()}:1")

    def compiled_step_factory(self) -> Callable[[], str]:
        index = 0

        def next_id() -> str:
            nonlocal index
            index += 1
            return self._id(f"compiled-step:{index}")

        return next_id

    def _id(self, identity: str) -> str:
        return str(uuid5(NAMESPACE_URL, f"nex:p65:{self.execution_id}:{identity}"))


def _planning_purpose(
    *,
    request: SemanticCandidateAdmissionRequest,
    work_intent: Mapping[str, Any],
    plan_stage: Any,
) -> str:
    if request.planning_source_type == "CLAIMED_WORKITEM":
        return "CLAIMED_WORK_EXECUTION"
    capability_id = str(work_intent.get("intent_label") or "")
    exact_profile = getattr(plan_stage, "has_exact_profile", None)
    if callable(exact_profile) and exact_profile(
        capability_id=capability_id,
        planning_source_type=request.planning_source_type,
        agent_type=request.agent_type,
        planning_purpose="DELEGATION",
    ):
        return "DELEGATION"
    return "INTERACTION_RESPONSE"


def _plan_profile_context(
    *,
    plan_stage: Any,
    request: SemanticCandidateAdmissionRequest,
    planning_purpose: str,
) -> dict[str, str]:
    if not callable(getattr(plan_stage, "has_exact_profile", None)):
        return {}
    return {
        "planning_source_type": request.planning_source_type,
        "agent_type": request.agent_type,
        "planning_purpose": planning_purpose,
    }


def _semantic_reuse_inputs(
    request: SemanticCandidateAdmissionRequest,
) -> dict[str, Any] | None:
    values = (
        request.reused_intent_evidence,
        request.reused_intent_candidate,
        request.reused_context_evidence,
        request.reused_context_candidate,
    )
    if request.semantic_reuse_decision is None:
        if any(value is not None for value in values):
            raise _error(
                409,
                "SEMANTIC_REUSE_DECISION_MISSING",
                "Reused semantic evidence requires an admitted reuse decision.",
            )
        return None
    try:
        decision = validate_semantic_reuse_decision(
            request.semantic_reuse_decision
        )
    except SemanticHandoffReuseError as exc:
        raise _error(
            409,
            "SEMANTIC_REUSE_DECISION_INVALID",
            "Semantic reuse decision is invalid.",
        ) from exc
    if decision["decision"] == "FULL_SEMANTIC_REPLAN":
        if any(value is not None for value in values):
            raise _error(
                409,
                "SEMANTIC_REUSE_INPUT_CONFLICT",
                "Full semantic replan cannot receive reused stage payloads.",
            )
        return None
    if decision["decision"] not in {
        "REUSE_INTENT_REBUILD_CONTEXT",
        "REUSE_INTENT_AUGMENT_CONTEXT",
    }:
        raise _error(
            409,
            "SEMANTIC_REUSE_DECISION_BLOCKED",
            "Semantic reuse decision does not permit target planning.",
        )
    source = request.planning_source
    handoff = source.get("semantic_handoff") if isinstance(source, Mapping) else None
    expected = {
        "target_agent_type": request.agent_type,
        "delegated_capability": (
            source.get("required_capability") if isinstance(source, Mapping) else None
        ),
        "project_scope_ref": request.project_id,
        "handoff_hash": (
            handoff.get("handoff_hash") if isinstance(handoff, Mapping) else None
        ),
    }
    if any(decision.get(field) != value for field, value in expected.items()):
        raise _error(
            409,
            "SEMANTIC_REUSE_SCOPE_CONFLICT",
            "Semantic reuse decision does not match target planning authority.",
        )
    records: dict[str, Any] = {"decision": decision}
    for stage, evidence_value, candidate_value in (
        ("INTENT", request.reused_intent_evidence, request.reused_intent_candidate),
        (
            "CONTEXT",
            request.reused_context_evidence,
            request.reused_context_candidate,
        ),
    ):
        if not isinstance(evidence_value, Mapping) or not isinstance(
            candidate_value, Mapping
        ):
            raise _error(
                409,
                "SEMANTIC_REUSE_INPUT_MISSING",
                "Semantic reuse requires admitted INTENT and CONTEXT evidence.",
            )
        try:
            evidence = validate_semantic_candidate_evidence(evidence_value)
        except SemanticCandidateEvidenceError as exc:
            raise _error(
                409,
                "SEMANTIC_REUSE_EVIDENCE_INVALID",
                "Reused semantic evidence is invalid.",
            ) from exc
        if (
            evidence["semantic_stage"] != stage
            or evidence["tenant_id"] != request.tenant_id
            or evidence["owner_subject_id"] != request.owner_subject_id
            or evidence["execution_id"] != decision["parent_execution_id"]
            or evidence["validation_outcome"] != "ADMITTED"
            or evidence["directive"] != "CONTINUE"
            or evidence["candidate_hash"]
            != semantic_sha256_hash_ref(dict(candidate_value))
        ):
            raise _error(
                409,
                "SEMANTIC_REUSE_EVIDENCE_CONFLICT",
                "Reused semantic evidence does not match its target handoff.",
            )
        records[f"{stage.lower()}_evidence"] = evidence
        records[f"{stage.lower()}_candidate"] = dict(candidate_value)
    return records


def _stage_projection(
    evidence: Mapping[str, Any], *, resumed: bool
) -> SemanticStageProjection:
    return SemanticStageProjection(
        semantic_stage=str(evidence["semantic_stage"]),
        candidate_id=str(evidence["candidate_id"]),
        candidate_hash=str(evidence["candidate_hash"]),
        directive=str(evidence["directive"]),
        validation_outcome=str(evidence["validation_outcome"]),
        prompt_template_version_id=str(evidence["prompt_template_version_id"]),
        model_profile=str(evidence["model_profile"]),
        model_ref=str(evidence["model_ref"]),
        resumed=resumed,
    )


def _stopped(
    mode: str,
    execution_id: str,
    stages: list[SemanticStageProjection],
    *,
    work_intent_id: str | None = None,
    agent_context_id: str | None = None,
) -> SemanticCandidateAdmissionResult:
    directive = stages[-1].directive
    return SemanticCandidateAdmissionResult(
        mode=mode,
        status="CANDIDATE_BLOCKED" if directive != "SHADOW_ONLY" else "SHADOW_ONLY",
        directive=directive,
        agent_execution_id=execution_id,
        work_intent_id=work_intent_id,
        agent_context_id=agent_context_id,
        stages=tuple(stages),
    )


def _require_stage_lineage(
    evidence: Mapping[str, Any],
    *,
    request: SemanticCandidateAdmissionRequest,
    execution_id: str,
    semantic_stage: str,
) -> None:
    if (
        evidence.get("tenant_id") != request.tenant_id
        or evidence.get("owner_subject_id") != request.owner_subject_id
        or evidence.get("execution_id") != execution_id
        or evidence.get("semantic_stage") != semantic_stage
        or evidence.get("candidate_revision") != 1
    ):
        raise _error(
            409,
            "CANDIDATE_EVIDENCE_LINEAGE_CONFLICT",
            "Semantic candidate evidence lineage does not match the request.",
        )


def _require_claimed_execution(
    execution: Mapping[str, Any] | None,
    request: SemanticCandidateAdmissionRequest,
) -> None:
    if execution is None:
        raise _error(
            404,
            "CLAIMED_EXECUTION_NOT_FOUND",
            "Claimed-work AgentExecution was not found.",
        )
    expected = {
        "tenant_id": request.tenant_id,
        "agent_type": request.agent_type,
        "project_id": request.project_id,
        "source_type": "CLAIMED_WORKITEM",
        "source_ref": request.source_ref,
        "work_item_ref": request.source_ref,
        "requester_ref": request.owner_subject_id,
    }
    if request.agent_type not in {"CA", "PA", "EA"} or any(
        str(execution.get(field)) != str(value) for field, value in expected.items()
    ):
        raise _error(
            409,
            "CLAIMED_EXECUTION_LINEAGE_CONFLICT",
            "Claimed-work planning source does not match AgentExecution authority.",
        )
    source = request.planning_source
    if (
        not isinstance(source, Mapping)
        or source.get("source_type") != "CLAIMED_WORKITEM"
        or source.get("source_ref") != request.source_ref
    ):
        raise _error(
            409,
            "CLAIMED_PLANNING_SOURCE_CONFLICT",
            "Claimed-work planning projection is missing or inconsistent.",
        )


def _request_text_value(field: str, value: object, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise _error(422, "PLANNING_REQUEST_INVALID", f"{field} is invalid.")
    return value.strip()


def _prompt_provenance(evidence: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "prompt_binding_id": evidence["prompt_binding_id"],
        "prompt_binding_key": evidence["prompt_binding_key"],
        "prompt_template_version_id": evidence["prompt_template_version_id"],
        "prompt_template_version": evidence["prompt_template_version"],
        "prompt_content_sha256": evidence["prompt_content_sha256"],
        "rendered_prompt_hash": evidence["rendered_prompt_hash"],
        "input_context_hash": evidence["input_context_hash"],
    }


def _model_provenance(evidence: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "model_profile": evidence["model_profile"],
        "model_ref": evidence["model_ref"],
        "deployment_id": evidence["deployment_id"],
        "mo_generation_id": evidence["mo_generation_id"],
    }


def _work_intent_provenance(evidence: Mapping[str, Any]) -> dict[str, Any]:
    prompt = _prompt_provenance(evidence)
    return {
        "prompt_binding_key": prompt["prompt_binding_key"],
        "prompt_template_version_id": prompt["prompt_template_version_id"],
        "prompt_content_sha256": prompt["prompt_content_sha256"],
        "rendered_prompt_hash": prompt["rendered_prompt_hash"],
        "model_profile": evidence["model_profile"],
        "model_ref": evidence["model_ref"],
    }


def _timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def attach_semantic_candidate_admission(
    app: Any,
    persistence: Any,
    agent_runtime: Any,
    *,
    prompt_store: Any,
    environ: Mapping[str, str] | None = None,
) -> SemanticCandidateAdmissionRuntime:
    resolved_environ = os.environ if environ is None else environ
    mode = planning_mode(environ)
    if mode == "disabled":
        runtime = SemanticCandidateAdmissionRuntime(
            mode=mode,
            available=False,
            service=None,
            unavailable_reason="planning_disabled",
        )
        app.state.ae_semantic_candidate_admission = runtime
        return runtime
    runtime_mode = getattr(agent_runtime, "mode", "disabled")
    if (mode == "required" and runtime_mode != "required") or (
        mode == "shadow" and runtime_mode not in {"shadow", "required"}
    ):
        raise _error(
            500,
            "SEMANTIC_RUNTIME_MODE_MISMATCH",
            "Planning and Agent Runtime modes are incompatible.",
        )
    session_factory = getattr(persistence, "api_session_factory", None)
    admission = getattr(agent_runtime, "admission", None)
    if session_factory is None or admission is None:
        if mode == "required":
            raise _error(
                503,
                "SEMANTIC_ADMISSION_PERSISTENCE_REQUIRED",
                "Required semantic admission needs AE PostgreSQL persistence.",
                True,
            )
        runtime = SemanticCandidateAdmissionRuntime(
            mode=mode,
            available=False,
            service=None,
            unavailable_reason="persistence_not_configured",
        )
        app.state.ae_semantic_candidate_admission = runtime
        return runtime

    candidate_storage = build_default_semantic_candidate_storage(environ)
    if mode == "required" and isinstance(
        candidate_storage, InMemorySemanticCandidateStorage
    ):
        raise _error(
            503,
            "SEMANTIC_CANDIDATE_STORAGE_REQUIRED",
            "Required semantic admission needs durable AE private storage.",
            True,
        )
    client = build_default_ae_mo_generation_client(environ)
    calibrations = SemanticCalibrationRegistry.from_environment(environ)
    registered_product_capabilities = load_product_capability_registry(resolved_environ)
    product_capability_retirements = load_product_capability_retirement_projection(
        resolved_environ,
        required=False,
    )
    product_capabilities = product_capability_retirements.selectable_registry(
        registered_product_capabilities
    )
    domain_intent_activators = build_active_product_domain_intent_activator_registry(
        resolved_environ,
        product_capability_registry=product_capabilities,
        retirement_projection=product_capability_retirements,
        session_factory=session_factory,
    )
    service_log_store = getattr(persistence, "service_log_store", None)
    context_repair_log_emitter = (
        ServiceLogEmitter(
            service_id="nex-ae-api",
            logger_name="nex_ae_api.semantic_candidate.context_repair",
            store=service_log_store,
            default_attributes={
                "boundary": "semantic_candidate_context_repair",
            },
        )
        if service_log_store is not None
        else None
    )
    service = DeterministicCandidateAdmissionService(
        mode=mode,
        admission=admission,
        intent_stage=LiveIntentCandidateService(client, prompt_store, calibrations),
        context_stage=LiveContextCandidateService(
            client,
            prompt_store,
            calibrations,
            context_repair_log_emitter,
        ),
        plan_stage=ProfileAwarePlanCandidateService(
            LivePlanCandidateService(client, prompt_store, calibrations),
            build_m1_plan_candidate_profile_registry(product_capabilities),
        ),
        evidence=SqlAlchemySemanticCandidateEvidenceRepository(session_factory),
        candidate_storage=candidate_storage,
        work_intents=SqlAlchemyWorkIntentRepository(session_factory),
        contexts=SqlAlchemyAgentContextRepository(session_factory),
        capabilities=SqlAlchemyCapabilitySnapshotRepository(session_factory),
        plans=SqlAlchemyAgentPlanRepository(session_factory),
        validations=SqlAlchemyPlanValidationRepository(session_factory),
        executable_plans=SqlAlchemyExecutablePlanRepository(session_factory),
        executions=SqlAlchemyAgentExecutionRepository(session_factory),
        domain_intent_activator_registry=domain_intent_activators,
        product_capability_registry=product_capabilities,
        product_capability_retirements=product_capability_retirements,
        diagnostic_evidence=diagnostic_evidence_recorder_from_environment(
            service_id="nex-ae-api",
            component="semantic-candidate-admission",
            environ=resolved_environ,
        ),
    )
    runtime = SemanticCandidateAdmissionRuntime(
        mode=mode,
        available=True,
        service=service,
        scheduler=(
            SqlAlchemyMultiStepEngine(session_factory, agent_runtime.jobs)
            if mode == "required" and getattr(agent_runtime, "jobs", None) is not None
            else None
        ),
    )
    app.state.ae_semantic_candidate_admission = runtime
    return runtime


@dataclass(frozen=True)
class _ChatTrustedContextResolver:
    tenant_id: str
    owner_subject_id: str
    interaction_id: str
    user_prompt: str = field(repr=False)
    retrieval_package: Mapping[str, Any] | None = field(repr=False)
    as_of: str

    def resolve(self, request: Any) -> TrustedContextResolution:
        if (
            request.tenant_id != self.tenant_id
            or request.principal_id != self.owner_subject_id
            or request.interaction_id != self.interaction_id
        ):
            raise _error(
                409,
                "TRUSTED_CONTEXT_SCOPE_MISMATCH",
                "Trusted context resolver scope does not match the request.",
            )
        manifest = [
            {
                "kind": "INTERACTION_REF",
                "source_ref": f"AE:INTERACTION:{self.interaction_id}",
                "source_version": "1",
                "content_hash": semantic_sha256_hash_ref(
                    {"interaction_text": self.user_prompt}
                ),
                "as_of": self.as_of,
            }
        ]
        retrieval_refs: tuple[Mapping[str, Any], ...] = ()
        evidence_refs: tuple[Mapping[str, Any], ...] = ()
        if self.retrieval_package is not None:
            package_id = _request_text(
                self.retrieval_package, "retrieval_package_id", 200
            )
            package_hash = _package_hash(self.retrieval_package)
            package_ref = {
                "system": "nex-cx",
                "resource_type": "RETRIEVAL_PACKAGE",
                "resource_id": package_id,
                "version": package_hash,
            }
            retrieval_refs = (package_ref,)
            evidence_refs = (package_ref,)
            manifest.append(
                {
                    "kind": "RETRIEVAL_PACKAGE_REF",
                    "source_ref": f"CX:RETRIEVAL_PACKAGE:{package_id}",
                    "source_version": package_hash,
                    "content_hash": package_hash,
                    "as_of": self.as_of,
                }
            )
        return TrustedContextResolution(
            project_ref=None,
            authority_ref=f"OA:SUBJECT:{self.owner_subject_id}",
            resolved_entities=(),
            retrieval_refs=retrieval_refs,
            evidence_refs=evidence_refs,
            conflicts=(),
            degradations=(),
            context_manifest=tuple(manifest),
            budget_tokens=4096,
            estimated_used_tokens=min(512, 128 + 64 * len(manifest)),
        )


def _package_hash(value: Mapping[str, Any]) -> str:
    candidate = value.get("package_hash")
    if isinstance(candidate, str):
        try:
            return validate_hash_ref(candidate)
        except ValueError:
            if len(candidate) == 64 and all(
                character in "0123456789abcdef" for character in candidate
            ):
                return f"sha256:{candidate}"
    return semantic_sha256_hash_ref(
        {
            "retrieval_package_id": value.get("retrieval_package_id"),
            "status": value.get("status"),
            "evidence_count": (
                len(value.get("evidence_items", []))
                if isinstance(value.get("evidence_items"), list)
                else 0
            ),
        }
    )


def _resource_label_hints(
    retrieval_package: Mapping[str, Any] | None,
) -> list[str]:
    if retrieval_package is None:
        return []
    labels: list[str] = []
    evidence_items = retrieval_package.get("evidence_items")
    if not isinstance(evidence_items, list):
        return labels
    for item in evidence_items:
        if not isinstance(item, Mapping):
            continue
        for key in ("document_title", "source_label", "resource_label"):
            label = _optional_request_text(item.get(key), 256)
            if label is not None and label not in labels:
                labels.append(label)
                break
        if len(labels) >= 32:
            break
    return labels


def _request_text(value: Mapping[str, Any], field_name: str, maximum: int) -> str:
    selected = _optional_request_text(value.get(field_name), maximum)
    if selected is None:
        raise _error(
            400,
            "SEMANTIC_ADMISSION_SCOPE_REQUIRED",
            f"{field_name} is required for semantic admission.",
        )
    return selected


def _optional_request_text(value: object, maximum: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise _error(
            400,
            "SEMANTIC_ADMISSION_REQUEST_INVALID",
            "Semantic admission request text is invalid.",
        )
    return value.strip()


def _error(
    status_code: int,
    error_code: str,
    detail: str,
    retryable: bool = False,
) -> SemanticCandidateAdmissionError:
    return SemanticCandidateAdmissionError(status_code, error_code, detail, retryable)


def _is_optional_product_fallback(
    error: SemanticCandidateAdmissionError,
    *,
    mode: str,
) -> bool:
    return (
        mode == "PROVIDER_ASSISTED_OPTIONAL"
        and error.retryable
        and error.error_code in _OPTIONAL_PRODUCT_FALLBACK_ERRORS
    )
