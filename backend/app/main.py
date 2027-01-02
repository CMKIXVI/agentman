"""AgentMan API: manifest registry and versioned evaluation service."""
from __future__ import annotations

import copy
from contextlib import asynccontextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from jsonschema import Draft202012Validator
from jsonschema import ValidationError as JSONSchemaValidationError
from pydantic import BaseModel, ConfigDict, Field

from .agent_capability_admission import (
    AdmissionConflict,
    AdmissionError,
    AdmissionNotFound,
    AgentCapabilityAdmission,
)
from .agent_factory import AgentFactoryError, generate_role_agents
from .authentication import require_authenticated_principal
from .authorization import authorize_capability
from .authorization_audit import AuthorizationAuditStore
from .authorization_policy import validate_authorization_policy
from .candidate_generation import (
    CandidateConflictError,
    CandidateGenerationService,
    CandidateValidationError,
)
from .candidate_promotion import (
    CandidatePromotionConflictError,
    CandidatePromotionNotFoundError,
    CandidatePromotionService,
    CandidatePromotionValidationError,
)
from .capability_lifecycle import (
    CapabilityDependencyError,
    CapabilityLifecycle,
    CapabilityLifecycleConflict,
)
from .capability_registry import (
    CapabilityConflictError,
    CapabilityNotFoundError,
    CapabilityRegistry,
    CapabilityValidationError,
)
from .cognitive_runtime import (
    CognitiveRunConflictError,
    CognitiveRunNotFoundError,
    CognitiveRunService,
    CognitiveRunValidationError,
)
from .company_factory import create_company_hierarchy
from .context_assembly import ContextAssemblyService, ContextAssemblyValidationError
from .enterprise_context import (
    ContextConflictError,
    ContextNotFoundError,
    ContextValidationError,
    EnterpriseContextService,
)
from .evaluation import (
    EvaluationProfileConflictError,
    EvaluationProfileNotFoundError,
    EvaluationRunNotFoundError,
    EvaluationService,
)
from .execution import (
    DeterministicFakeProvider,
    ExecutionConflictError,
    ExecutionNotFoundError,
    ExecutionPolicyError,
    ExecutionService,
    ProviderError,
)
from .execution_jobs import (
    DurableExecutionJobService,
    JobConflictError,
    JobLeaseError,
    JobNotFoundError,
)
from .experience import (
    ExecutionExperienceService,
    ExperienceConflictError,
    ExperienceNotFoundError,
    ExperienceValidationError,
)
from .experiment_comparison import (
    ExperimentComparisonConflictError,
    ExperimentComparisonNotFoundError,
    ExperimentComparisonService,
    ExperimentComparisonValidationError,
)
from .learning import derive_experience_lessons
from .lesson_governance import (
    LessonReviewConflictError,
    LessonReviewNotFoundError,
    LessonReviewService,
    LessonReviewValidationError,
)
from .model_routing import ModelInventoryItem, route_model
from .openai_provider import OpenAICompatibleProvider
from .postgresql_connectors import PostgreSQLConnectorRegistry
from .postgresql_ingestion import PostgreSQLSnapshotIngestion
from .postgresql_provenance import PostgreSQLProvenanceVerifier
from .principal import Principal
from .registry import AgentNotFoundError, AgentRegistry, VersionConflictError
from .tenant_registry import TenantNotFoundError, TenantRegistry
from .validation import validate_evaluation_profile, validate_manifest
from .workflow_artifact_registry import (
    WorkflowArtifactConflictError,
    WorkflowArtifactNotFoundError,
    WorkflowArtifactRegistry,
    WorkflowArtifactValidationError,
)
from .workflow_contract import validate_workflow
from .workflow_recovery import WorkflowRecoveryCoordinator
from .workflow_runtime import (
    DurableWorkflowRuntime,
    WorkflowRunActionUnavailable,
    WorkflowRunConflict,
    WorkflowRunNotFound,
)


def require_active_tenant_principal(
    request: Request,
    principal: Principal = Depends(require_authenticated_principal),  # noqa: B008
) -> Principal:
    """Require an OIDC principal whose server-owned tenant is currently active."""
    if principal.tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"message": "Tenant context is required", "reason": "missing_tenant"},
        )
    try:
        tenant = request.app.state.tenants.get(principal.tenant_id)
    except (TenantNotFoundError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"message": "Tenant is not provisioned", "reason": "tenant_not_provisioned"},
        ) from exc
    if not tenant.is_accessible:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"message": "Tenant is not active", "reason": "tenant_inactive"},
        )
    return principal


AUTHENTICATED_PRINCIPAL = Depends(require_active_tenant_principal)




class ModelInventoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=256)
    status: str = Field(min_length=1, max_length=64)
    size_bytes: int = Field(gt=0)
    parameter_billions: float | None = Field(default=None, gt=0)
    benchmark: dict[str, float] | None = None
    calls: int = Field(default=0, ge=0)
    failures: int = Field(default=0, ge=0)


class ModelRoutingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workload: str = Field(min_length=1, max_length=32)
    language: str = Field(default="en", min_length=1, max_length=32)
    models: list[ModelInventoryRequest] = Field(max_length=500)
    assignments: dict[str, str] = Field(default_factory=dict)
    profile: Literal["EDGE", "BALANCED", "MAX"] = "BALANCED"
    memory_gb: float | None = Field(default=None, gt=0)
    context_tokens: int = Field(default=1, ge=1, le=2_000_000)


class WorkflowExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company_id: str = Field(min_length=1, max_length=256)
    input: dict[str, Any] = Field(default_factory=dict)


class WorkflowArtifactRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition: dict[str, Any]


class CapabilityContractRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contract: dict[str, Any]


class CapabilityInvocationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input: Any


class CapabilityDependenciesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dependencies: list[dict[str, str]] = Field(max_length=64)
    expected_revision: int | None = Field(default=None, ge=0)


class CapabilityLifecycleTransitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(default="operator", min_length=1, max_length=512)
    expected_revision: int | None = Field(default=None, ge=0)


class ManifestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    manifest: dict[str, Any]


class EvaluationProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: dict[str, Any]


class CloneRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_version: str = Field(
        pattern=r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$"
    )
    overrides: dict[str, Any] = Field(default_factory=dict)


class CandidateGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_version: str = Field(
        pattern=r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$"
    )
    operator_ids: list[str] = Field(min_length=1, max_length=5)
    seed: int = Field(ge=0, le=4294967295)


class ExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input: Any
    max_output_tokens: int = Field(default=1024, ge=1, le=8192)


class ExecutionJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input: Any
    max_output_tokens: int = Field(default=1024, ge=1, le=8192)


class WorkerClaimRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    worker_id: str = Field(min_length=1, max_length=128)
    lease_seconds: int = Field(default=30, ge=1, le=3600)


class WorkerRecoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    supervisor_id: str = Field(default="recovery", min_length=1, max_length=128)


class WorkerLeaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str = Field(min_length=2, max_length=128)
    worker_id: str = Field(min_length=1, max_length=128)
    lease_token: str = Field(min_length=1, max_length=128)


class WorkerCompleteRequest(WorkerLeaseRequest):
    result: dict[str, Any]


class WorkerCancelConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str = Field(min_length=2, max_length=128)
    actor_id: str = Field(min_length=1, max_length=128)
    worker_id: str | None = Field(default=None, min_length=1, max_length=128)
    lease_token: str | None = Field(default=None, min_length=1, max_length=128)


class WorkerFailRequest(WorkerLeaseRequest):
    error_code: str = Field(min_length=1, max_length=128)


class EvaluationCaseSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(min_length=1, max_length=128)
    output: Any
    latency_ms: float = Field(ge=0)
    cost_usd: float = Field(ge=0)


class EvaluationRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile_id: str = Field(min_length=3, max_length=128)
    profile_version: str = Field(min_length=1, max_length=128)
    results: list[EvaluationCaseSubmission] = Field(max_length=500)


class EvaluationExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile_id: str = Field(min_length=3, max_length=128)
    profile_version: str = Field(min_length=1, max_length=128)
    max_output_tokens: int = Field(default=1024, ge=1, le=8192)


class ExperienceRecordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    execution_id: str = Field(min_length=1, max_length=128)
    evaluation_run_id: str = Field(min_length=1, max_length=128)
    workload_ref: str = Field(min_length=1, max_length=512)
    workload_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")


class LearningLessonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lesson_type: str = Field(min_length=2, max_length=64)
    statement: str = Field(min_length=1, max_length=2000)
    evidence_refs: list[str] = Field(min_length=1, max_length=20)
    source_kind: Literal["deterministic_rule", "human_review", "model_proposal"]
    extractor_version: str = Field(min_length=1, max_length=128)
    confidence: float = Field(ge=0, le=1)


class LessonReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    reason: str = Field(min_length=10, max_length=2000)


class ExperimentComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: str = Field(min_length=1, max_length=128)
    parent_version: str = Field(min_length=1, max_length=128)
    candidate_version: str = Field(min_length=1, max_length=128)
    parent_evaluation_run_id: str = Field(min_length=1, max_length=128)
    candidate_evaluation_run_id: str = Field(min_length=1, max_length=128)
    workload_ref: str = Field(min_length=1, max_length=512)
    workload_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")


class CandidatePromotionReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    reason: str = Field(min_length=10, max_length=2000)


class CognitiveRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal_ref: str = Field(min_length=1, max_length=1024)
    agent_ref: str = Field(min_length=3, max_length=512)


class CognitiveEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: str = Field(min_length=1, max_length=32)
    event_type: str = Field(min_length=3, max_length=64)
    evidence_status: Literal["unverified", "verified", "not_applicable"] = "unverified"
    input_refs: list[str] = Field(default_factory=list, max_length=100)
    output_refs: list[str] = Field(default_factory=list, max_length=100)
    evidence_refs: list[str] = Field(default_factory=list, max_length=100)
    payload: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = Field(default=None, min_length=2, max_length=128)
    causation_event_id: str | None = None
    correlation_id: str | None = Field(default=None, min_length=1, max_length=128)


class CognitiveContextRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity_ids: list[str] | None = Field(default=None, min_length=1, max_length=12)
    search: str | None = Field(default=None, min_length=1, max_length=128)
    include_inferences: bool = False
    limit: int = Field(default=8, ge=1, le=12)
    include_proposed_lessons: bool = False
    memory_tags: list[str] = Field(default_factory=list, max_length=8)
    memory_search: str | None = Field(default=None, min_length=1, max_length=128)
    memory_limit: int = Field(default=4, ge=1, le=4)


class PostgreSQLConnectorRegistrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connector_id: str = Field(min_length=2, max_length=128)
    source_ref: str = Field(min_length=1, max_length=1024)
    key_id: str = Field(min_length=2, max_length=128)
    public_key: str = Field(min_length=40, max_length=64)


class PostgreSQLConnectorKeyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key_id: str = Field(min_length=2, max_length=128)
    public_key: str = Field(min_length=40, max_length=64)


class PostgreSQLConnectorAttestationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    algorithm: Literal["Ed25519"]
    key_id: str = Field(min_length=1, max_length=128)
    signed_at: str = Field(min_length=20, max_length=40)
    signature: str = Field(min_length=80, max_length=128)


class PostgreSQLSnapshotIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_ref: str = Field(min_length=1, max_length=1024)
    snapshot: dict[str, Any]
    connector_id: str | None = Field(default=None, min_length=2, max_length=128)
    attestation: PostgreSQLConnectorAttestationRequest | None = None


class CompanyHierarchyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    industry: str = Field(default="", max_length=120)
    departments: list[str] = Field(min_length=1, max_length=30)

class CompanyAgentFactoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_id: str = Field(min_length=1, max_length=128)
    model_id: str = Field(min_length=1, max_length=256)

class AgentCapabilityAdmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capability_id: str = Field(min_length=3, max_length=128)
    capability_version: str = Field(min_length=1, max_length=128)


class AgentCapabilityExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input: dict[str, Any] = Field(default_factory=dict)
    max_attempts: int = Field(default=1, ge=1, le=5)


class AgentCapabilityRevocationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=10, max_length=512)


class ContextEntityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity_id: str = Field(min_length=2, max_length=128)
    entity_type: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=256)
    description: str = Field(default="", max_length=2000)
    attributes: dict[str, Any]
    assertion_class: Literal["observed_fact", "inferred", "ai_hypothesis", "human_validated"]
    confidence: float = Field(ge=0, le=1)
    valid_from: str | None = None
    valid_to: str | None = None


class ContextEntityVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    entity: ContextEntityRequest


class ContextRelationshipRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relationship_id: str = Field(min_length=2, max_length=128)
    relationship_type: str = Field(min_length=2, max_length=64)
    source_entity_id: str = Field(min_length=2, max_length=128)
    source_version: int = Field(ge=1)
    target_entity_id: str = Field(min_length=2, max_length=128)
    target_version: int = Field(ge=1)
    attributes: dict[str, Any] = Field(default_factory=dict)
    assertion_class: Literal["observed_fact", "inferred", "ai_hypothesis", "human_validated"]
    confidence: float = Field(ge=0, le=1)
    valid_from: str | None = None
    valid_to: str | None = None


class ContextEvidenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evidence_id: str = Field(min_length=2, max_length=128)
    entity_id: str = Field(min_length=2, max_length=128)
    entity_version: int = Field(ge=1)
    relationship_id: str | None = Field(default=None, min_length=2, max_length=128)
    relationship_version: int | None = Field(default=None, ge=1)
    source_kind: Literal[
        "database_metadata", "api_metadata", "repository_metadata",
        "configuration_metadata", "event_log", "human_attestation",
        "agent_analysis", "other"
    ]
    source_ref: str = Field(min_length=1, max_length=1024)
    source_hash: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")
    observed_at: str
    confidence: float = Field(ge=0, le=1)
    validation_status: Literal["unverified"] = "unverified"
    metadata: dict[str, Any] = Field(default_factory=dict)



class ContextEvidenceReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["validated", "rejected"]
    reason: str = Field(min_length=10, max_length=2000)
    confirmed_source_hash: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")


MUTABLE_MANIFEST_FIELDS = {
    "name", "description", "purpose", "behavior", "model_binding",
    "workflow_ref", "memory", "knowledge_sources", "policy_refs",
    "dependencies", "runtime_targets", "evaluation_profile_refs", "tags",
}


def merge_overrides(target: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    for key, value in overrides.items():
        if key in target and isinstance(target[key], dict) and isinstance(value, dict):
            target[key] = merge_overrides(copy.deepcopy(target[key]), value)
        else:
            target[key] = copy.deepcopy(value)
    return target


def record_response(record: Any) -> dict[str, Any]:
    return {
        "agent_id": record.agent_id,
        "version": record.version,
        "content_hash": record.content_hash,
        "manifest": record.manifest,
        "parent_artifact_id": record.parent_artifact_id,
        "created_at": record.created_at,
        "artifact_id": f"{record.agent_id}@{record.version}",
    }



def load_authorization_policies() -> list[dict[str, Any]]:
    """Load validated explicit policies; an absent file means deny all."""
    configured = os.getenv("AGENTMAN_AUTHORIZATION_POLICIES_PATH")
    if not configured:
        return []
    try:
        import json

        policies = json.loads(Path(configured).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError("Unable to load AgentMan authorization policies") from exc
    if not isinstance(policies, list):
        raise TypeError("AgentMan authorization policy document must be a JSON array")
    for index, policy in enumerate(policies):
        if not isinstance(policy, dict):
            raise TypeError(f"AgentMan authorization policy at index {index} is not an object")
        errors = validate_authorization_policy(policy)
        if errors:
            raise RuntimeError(
                f"Invalid AgentMan authorization policy at index {index}: {errors}"
            )
    return policies


def enforce_authorization(
    app: FastAPI,
    principal: Principal,
    capability_id: str,
    action: str,
    resource_id: str,
) -> None:
    decision = authorize_capability(
        principal,
        capability_id,
        action,
        resource_id,
        app.state.authorization_policies,
    )
    if hasattr(app.state, "authorization_audit"):
        # Audit both grants and denials; failure to persist the decision fails closed.
        app.state.authorization_audit.append(
            principal, capability_id, action, resource_id, decision
        )
    if not decision["allowed"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"message": "Access denied", "reason": decision["reason"]},
        )


def load_job_handler_allowlist() -> set[tuple[str, str, str]]:
    """Load exact workload handlers from trusted server configuration."""
    raw = os.getenv("AGENTMAN_JOB_ALLOWED_HANDLERS", "[]")
    try:
        entries = json.loads(raw)
    except ValueError as exc:
        raise RuntimeError("AGENTMAN_JOB_ALLOWED_HANDLERS must be valid JSON") from exc
    if not isinstance(entries, list):
        raise TypeError("AGENTMAN_JOB_ALLOWED_HANDLERS must be a JSON array")
    allowed: set[tuple[str, str, str]] = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {
            "workload_kind", "handler_id", "handler_version"
        }:
            raise ValueError("Each job handler entry must contain exactly workload_kind, handler_id and handler_version")
        values = (entry["workload_kind"], entry["handler_id"], entry["handler_version"])
        if not all(isinstance(value, str) and value.strip() for value in values):
            raise ValueError("Job handler fields must be non-empty strings")
        if values[0] not in {"provider_invocation", "sandbox_workload"}:
            raise ValueError("Unsupported job workload kind")
        allowed.add(values)
    return allowed



def load_capability_handler_bindings(
    allowed_handlers: set[tuple[str, str, str]],
) -> dict[tuple[str, str], tuple[str, str, str]]:
    """Bind immutable capability versions to exact server-allowlisted handlers."""
    raw = os.getenv("AGENTMAN_CAPABILITY_HANDLERS", "[]")
    try:
        entries = json.loads(raw)
    except ValueError as exc:
        raise RuntimeError("AGENTMAN_CAPABILITY_HANDLERS must be valid JSON") from exc
    if not isinstance(entries, list):
        raise TypeError("AGENTMAN_CAPABILITY_HANDLERS must be a JSON array")
    bindings: dict[tuple[str, str], tuple[str, str, str]] = {}
    required = {
        "capability_id", "version", "workload_kind", "handler_id", "handler_version"
    }
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != required:
            raise ValueError("Each capability handler entry must contain exactly capability_id, version, workload_kind, handler_id and handler_version")
        capability_id, version = entry["capability_id"], entry["version"]
        handler = (entry["workload_kind"], entry["handler_id"], entry["handler_version"])
        if not all(isinstance(value, str) and value.strip() for value in (capability_id, version, *handler)):
            raise ValueError("Capability handler binding fields must be non-empty strings")
        key = (capability_id, version)
        if key in bindings:
            raise ValueError(f"Duplicate capability handler binding: {capability_id}@{version}")
        if handler not in allowed_handlers:
            raise ValueError(f"Capability handler is not present in AGENTMAN_JOB_ALLOWED_HANDLERS: {handler[1]}@{handler[2]}")
        bindings[key] = handler
    return bindings


def require_job_worker(authorization: str | None) -> None:
    """Authenticate internal worker endpoints with a dedicated server secret."""
    expected = os.getenv("AGENTMAN_JOB_WORKER_TOKEN")
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Execution worker authentication is not configured",
        )
    parts = authorization.split() if authorization else []
    if (
        len(parts) != 2
        or parts[0].lower() != "bearer"
        or not hmac.compare_digest(parts[1], expected)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Execution worker authentication failed",
            headers={"WWW-Authenticate": "Bearer"},
        )


@asynccontextmanager
async def _application_lifespan(app: FastAPI):
    """Close API-owned stores using the supported ASGI lifespan contract."""
    yield
    close_stores = getattr(app.state, "close_stores", None)
    if close_stores is not None:
        close_stores()


def create_app(database_path: str | None = None) -> FastAPI:
    app = FastAPI(
        title="AgentMan API",
        version="0.2.0",
        description=(
            "Frontend-independent API for versioned agent manifests and "
            "deterministic evaluation of submitted agent outputs."
        ),
        lifespan=_application_lifespan,
    )
    db_path = database_path or os.getenv(
        "AGENTMAN_DATABASE_PATH",
        str(Path(__file__).resolve().parents[1] / "data" / "agentman.sqlite3"),
    )
    app.state.authorization_policies = load_authorization_policies()
    app.state.authorization_audit = AuthorizationAuditStore(db_path)
    app.state.capabilities = CapabilityRegistry(db_path)
    app.state.capability_lifecycle = CapabilityLifecycle(db_path, app.state.capabilities)
    app.state.workflow_artifacts = WorkflowArtifactRegistry(db_path, app.state.capability_lifecycle)
    app.state.workflow_runtime = DurableWorkflowRuntime(db_path)
    app.state.job_handler_allowlist = load_job_handler_allowlist()
    app.state.capability_handler_bindings = load_capability_handler_bindings(
        app.state.job_handler_allowlist
    )
    app.state.execution_jobs = DurableExecutionJobService(
        db_path, allowed_handlers=app.state.job_handler_allowlist
    )
    app.state.tenants = TenantRegistry(db_path)
    app.state.registry = AgentRegistry(db_path)
    app.state.agent_capability_admissions = AgentCapabilityAdmission(
        db_path, app.state.registry, app.state.capabilities,
        app.state.capability_lifecycle, app.state.capability_handler_bindings,
    )
    app.state.evaluations = EvaluationService(db_path)
    configured_providers = [DeterministicFakeProvider()]
    openai_provider = OpenAICompatibleProvider.from_environment()
    if openai_provider is not None:
        configured_providers.append(openai_provider)
    app.state.executions = ExecutionService(
        db_path, app.state.registry, providers=configured_providers
    )
    app.state.experiences = ExecutionExperienceService(db_path)
    app.state.lesson_reviews = LessonReviewService(db_path)
    app.state.cognitive_runs = CognitiveRunService(db_path)
    app.state.candidate_generation = CandidateGenerationService(app.state.registry)
    app.state.experiment_comparisons = ExperimentComparisonService(db_path)
    app.state.candidate_promotions = CandidatePromotionService(db_path)
    app.state.enterprise_context = EnterpriseContextService(db_path)
    app.state.context_assembly = ContextAssemblyService(app.state.enterprise_context)
    app.state.postgresql_ingestion = PostgreSQLSnapshotIngestion(app.state.enterprise_context)
    app.state.postgresql_connectors = PostgreSQLConnectorRegistry(db_path)

    def close_stores() -> None:
        """Close every API-owned SQLite store during process shutdown."""
        for store in (
            app.state.execution_jobs,
            app.state.executions,
            app.state.experiences,
            app.state.lesson_reviews,
            app.state.candidate_promotions,
            app.state.experiment_comparisons,
            app.state.cognitive_runs,
            app.state.enterprise_context,
            app.state.evaluations,
            app.state.registry,
            app.state.tenants,
            app.state.authorization_audit,
            app.state.workflow_runtime,
            app.state.workflow_artifacts,
            app.state.capability_lifecycle,
            app.state.capabilities,
            app.state.postgresql_connectors,
        ):
            store.close()

    app.state.close_stores = close_stores

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "agentman-api"}




    @app.post("/v1/models/route")
    def route_local_model(request: ModelRoutingRequest, principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        enforce_authorization(app, principal, "model.routing", "model.route", "local-inventory")
        try:
            inventory = [ModelInventoryItem(**item.model_dump()) for item in request.models]
            return route_model(workload=request.workload, language=request.language, models=inventory,
                assignments=request.assignments, profile=request.profile, memory_gb=request.memory_gb, context_tokens=request.context_tokens)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.post("/v1/workflows/validate")
    def validate_workflow_definition(
        request: WorkflowArtifactRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        """Validate graph structure without resolving capabilities or persisting an artifact."""
        workflow_id = request.definition.get("workflow_id", "workflow-draft")
        enforce_authorization(app, principal, "workflow.registry", "workflow.validate", workflow_id)
        errors = validate_workflow(request.definition)
        return {"valid": not errors, "errors": errors}

    @app.post("/v1/workflows", status_code=status.HTTP_201_CREATED)
    def register_workflow(request: WorkflowArtifactRequest, principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        workflow_id = request.definition.get("workflow_id", "")
        enforce_authorization(app, principal, "workflow.registry", "workflow.register", workflow_id)
        validation_errors = validate_workflow(request.definition)
        if validation_errors:
            raise HTTPException(
                status_code=422,
                detail={"message": "Workflow validation failed", "errors": validation_errors},
            )
        agent_ref = request.definition.get("agent_ref")
        if agent_ref is not None:
            agent_id, agent_version = agent_ref.rsplit("@", 1)
            try:
                app.state.registry.get(agent_id, agent_version, principal.tenant_id)
            except AgentNotFoundError as exc:
                raise HTTPException(
                    status_code=404,
                    detail="Pinned workflow agent version was not found in this tenant",
                ) from exc
        try:
            record, created = app.state.workflow_artifacts.register(request.definition, principal.tenant_id, principal.subject_id)
        except WorkflowArtifactConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except WorkflowArtifactValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"workflow_id":record.workflow_id,"version":record.version,"content_hash":record.content_hash,
                "definition":record.definition,"dependency_pins":record.dependency_pins,
                "created_at":record.created_at,"created":created}

    @app.get("/v1/workflows")
    def list_workflows(limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0),
                       principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        enforce_authorization(app, principal, "workflow.registry", "workflow.read", "tenant-workflows")
        items = app.state.workflow_artifacts.list(principal.tenant_id, limit, offset)
        return {"items":[{"workflow_id":x.workflow_id,"version":x.version,"content_hash":x.content_hash,
                          "dependency_pins":x.dependency_pins,"created_at":x.created_at} for x in items],
                "limit":limit,"offset":offset}

    @app.get("/v1/workflows/{workflow_id}/versions/{version}")
    def get_workflow(workflow_id: str, version: str, principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        enforce_authorization(app, principal, "workflow.registry", "workflow.read", workflow_id)
        try:
            item = app.state.workflow_artifacts.get(principal.tenant_id, workflow_id, version)
        except WorkflowArtifactNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Workflow version not found") from exc
        return {"workflow_id":item.workflow_id,"version":item.version,"content_hash":item.content_hash,
                "definition":item.definition,"dependency_pins":item.dependency_pins,
                "created_by":item.created_by,"created_at":item.created_at}

    def register_workflow_actions(artifact: Any) -> None:
        """Register exact capability and agent pins with per-invocation admission checks."""
        tool_nodes = [node for node in artifact.definition["nodes"] if node["type"] == "tool"]
        if not tool_nodes:
            return
        agent_ref = artifact.definition.get("agent_ref")
        if not isinstance(agent_ref, str) or "@" not in agent_ref:
            raise WorkflowRunActionUnavailable(
                "tool workflows must be migrated with an immutable agent_ref before execution"
            )
        agent_id, agent_version = agent_ref.rsplit("@", 1)
        if not agent_id or not agent_version:
            raise WorkflowRunActionUnavailable("workflow agent_ref is malformed")
        for node in tool_nodes:
            capability_id, capability_version = node["capability_ref"].rsplit("@", 1)
            action_name = "capability:" + node["capability_ref"]
            if action_name in app.state.workflow_runtime.actions:
                continue
            def dispatch(payload, context, cid=capability_id, cv=capability_version):
                principal = context["principal"]
                pinned_agent_ref = context.get("agent_ref")
                if not isinstance(pinned_agent_ref, str) or "@" not in pinned_agent_ref:
                    raise WorkflowRunActionUnavailable("workflow agent pin is missing")
                aid, av = pinned_agent_ref.rsplit("@", 1)
                if not aid or not av:
                    raise WorkflowRunActionUnavailable("workflow agent pin is malformed")
                try:
                    admission = app.state.agent_capability_admissions.resolve_one_for_execution(
                        principal.tenant_id, aid, av, cid, cv
                    )
                except AdmissionNotFound as exc:
                    raise WorkflowRunActionUnavailable(
                        "workflow capability has no approved admission for its pinned agent version"
                    ) from exc
                except (AdmissionConflict, AdmissionError) as exc:
                    raise WorkflowRunActionUnavailable(
                        "workflow capability admission is no longer executable"
                    ) from exc
                capability = app.state.capabilities.get(cid, cv, principal.tenant_id)
                app.state.capability_lifecycle.resolve(principal.tenant_id, cid, cv)
                profile = capability.contract.get("permission_profile", {})
                actions = profile.get("actions", [])
                if profile.get("principal_scope") != principal.principal_type or len(actions) != 1:
                    raise ValueError("capability principal scope mismatch")
                Draft202012Validator(capability.contract["input_schema"]).validate(payload)
                enforce_authorization(app, principal, cid, actions[0], cid)
                binding = (
                    admission["workload_kind"],
                    admission["handler_id"],
                    admission["handler_version"],
                )
                if app.state.capability_handler_bindings.get((cid, cv)) != binding:
                    raise WorkflowRunActionUnavailable("trusted capability handler binding changed")
                kind, handler, handler_version = binding
                key = "wf-" + hashlib.sha256((context["run_id"] + ":" + context["node_id"] + ":" + cid + ":" + cv).encode()).hexdigest()[:48]
                job, _ = app.state.execution_jobs.create(
                    tenant_id=principal.tenant_id, subject_id=principal.subject_id,
                    principal_type=principal.principal_type, workload_kind=kind,
                    handler_id=handler, handler_version=handler_version,
                    workload_ref="capability:" + cid + "@" + cv, workload_hash=capability.content_hash,
                    payload={
                        "execution_kind": "workflow_capability_invocation",
                        "admission_id": admission["admission_id"],
                        "agent_id": aid,
                        "agent_version": av,
                        "agent_hash": admission["agent_hash"],
                        "capability_id": cid,
                        "version": cv,
                        "capability_hash": admission["capability_hash"],
                        "input": payload,
                    },
                    idempotency_key=key, correlation_id=context["run_id"])
                if job["state"] == "succeeded":
                    result = job.get("result")
                    if (not isinstance(result, dict) or result.get("capability_id") != cid
                            or result.get("version") != cv or not isinstance(result.get("output"), dict)):
                        raise WorkflowRunConflict("completed capability job result is invalid")
                    return result
                return app.state.workflow_runtime.pending_job_reference(job["job_id"], job["state"])
            app.state.workflow_runtime.register_action(action_name, dispatch)

    @app.post("/v1/workflows/{workflow_id}/versions/{version}/runs", status_code=status.HTTP_202_ACCEPTED)
    def execute_workflow(workflow_id: str, version: str, request: WorkflowExecutionRequest,
        idempotency_key: str = Header(alias="Idempotency-Key"),
        principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        enforce_authorization(app, principal, "workflow.runtime", "workflow.run", workflow_id)
        try:
            artifact = app.state.workflow_artifacts.get(principal.tenant_id, workflow_id, version)
            register_workflow_actions(artifact)
            result, created = app.state.workflow_runtime.execute(
                artifact, principal.tenant_id, request.company_id, principal.subject_id,
                idempotency_key, request.input, {
                    "principal": principal,
                    "agent_ref": artifact.definition.get("agent_ref"),
                })
            return {**result,"created":created}
        except WorkflowArtifactNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Workflow version not found") from exc
        except WorkflowRunConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except WorkflowRunActionUnavailable as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except (ValueError, JSONSchemaValidationError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.post("/v1/workflow-runs/{run_id}/resume", status_code=status.HTTP_202_ACCEPTED)
    def resume_workflow_run(run_id: str, company_id: str = Query(min_length=1, max_length=256),
        principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        enforce_authorization(app, principal, "workflow.runtime", "workflow.run", run_id)
        try:
            current = app.state.workflow_runtime.get(run_id, principal.tenant_id, company_id)
            if current["subject_id"] != principal.subject_id:
                raise WorkflowRunNotFound(run_id)
            if current["status"] == "succeeded":
                return {"run": current, "resumed": False}
            waiting = [node for node in current["nodes"] if node["status"] == "waiting"]
            if len(waiting) != 1:
                raise WorkflowRunConflict("workflow run is not waiting for exactly one capability job")
            artifact = app.state.workflow_artifacts.get(
                principal.tenant_id, current["workflow_id"], current["workflow_version"])
            register_workflow_actions(artifact)
            job_id = waiting[0]["output"].get("execution_job_id")
            job = app.state.execution_jobs.get(job_id, principal.tenant_id)
            result, resumed = app.state.workflow_runtime.resume(
                run_id, artifact, principal.tenant_id, company_id, principal.subject_id,
                job, {
                    "principal": principal,
                    "agent_ref": artifact.definition.get("agent_ref"),
                })
            return {"run": result, "resumed": resumed}
        except WorkflowRunNotFound as exc:
            raise HTTPException(status_code=404, detail="Workflow run not found") from exc
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Capability execution job not found") from exc
        except WorkflowRunConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except WorkflowRunActionUnavailable as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except (ValueError, JSONSchemaValidationError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/workflow-runs/reconcile", status_code=status.HTTP_200_OK)
    def reconcile_workflow_runs(
        company_id: str = Query(min_length=1, max_length=256),
        limit: int = Query(default=25, ge=1, le=100),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "workflow.runtime", "workflow.reconcile", company_id)
        coordinator = WorkflowRecoveryCoordinator(
            app.state.workflow_runtime, app.state.execution_jobs, app.state.workflow_artifacts
        )
        try:
            return coordinator.reconcile(
                tenant_id=principal.tenant_id, company_id=company_id,
                subject_id=principal.subject_id, register_actions=register_workflow_actions,
                context={"principal": principal}, limit=limit,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/workflow-runs")
    def list_workflow_runs(company_id: str = Query(min_length=1,max_length=256),
        limit: int = Query(default=50,ge=1,le=100), offset: int = Query(default=0,ge=0),
        principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str,Any]:
        enforce_authorization(app,principal,"workflow.runtime","workflow.read",company_id)
        items=app.state.workflow_runtime.list(principal.tenant_id,company_id,limit,offset)
        return {"items":items,"count":len(items),"limit":limit,"offset":offset}

    @app.get("/v1/workflow-runs/{run_id}")
    def get_workflow_run(run_id: str,company_id: str=Query(min_length=1,max_length=256),
        principal: Principal=AUTHENTICATED_PRINCIPAL) -> dict[str,Any]:
        enforce_authorization(app,principal,"workflow.runtime","workflow.read",company_id)
        try: return app.state.workflow_runtime.get(run_id,principal.tenant_id,company_id)
        except WorkflowRunNotFound as exc: raise HTTPException(status_code=404,detail="Workflow run not found") from exc

    @app.get("/v1/workflow-runs/{run_id}/events")
    def get_workflow_events(run_id: str,company_id: str=Query(min_length=1,max_length=256),
        limit: int=Query(default=200,ge=1,le=500),principal: Principal=AUTHENTICATED_PRINCIPAL) -> dict[str,Any]:
        enforce_authorization(app,principal,"workflow.runtime","workflow.events.read",company_id)
        try:
            items=app.state.workflow_runtime.events(run_id,principal.tenant_id,company_id,limit)
            return {"items":items,"count":len(items)}
        except WorkflowRunNotFound as exc: raise HTTPException(status_code=404,detail="Workflow run not found") from exc

    @app.post("/v1/capabilities", status_code=status.HTTP_201_CREATED)
    def register_capability(
        request: CapabilityContractRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        capability_id = request.contract.get("capability_id", "")
        enforce_authorization(app, principal, "capability.registry", "capability.register", capability_id)
        try:
            record, created = app.state.capabilities.register(request.contract, principal.tenant_id)
        except CapabilityValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except CapabilityConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {
            "capability_id": record.capability_id, "version": record.version,
            "content_hash": record.content_hash, "contract": record.contract,
            "created_at": record.created_at, "created": created,
        }

    @app.get("/v1/capabilities")
    def list_capabilities(
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "capability.registry", "capability.read", "*")
        records = app.state.capabilities.list(principal.tenant_id, limit, offset)
        return {
            "items": [{
                "capability_id": item.capability_id, "version": item.version,
                "content_hash": item.content_hash, "contract": item.contract,
                "created_at": item.created_at,
            } for item in records],
            "limit": limit, "offset": offset,
        }

    @app.get("/v1/capabilities/{capability_id}/versions/{version}")
    def get_capability(
        capability_id: str, version: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "capability.registry", "capability.read", capability_id)
        try:
            record = app.state.capabilities.get(capability_id, version, principal.tenant_id)
        except CapabilityNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {
            "capability_id": record.capability_id, "version": record.version,
            "content_hash": record.content_hash, "contract": record.contract,
            "created_at": record.created_at,
        }



    @app.get("/v1/capabilities/{capability_id}/versions/{version}/lifecycle")
    def get_capability_lifecycle(capability_id: str, version: str, principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        enforce_authorization(app, principal, "capability.registry", "capability.read", capability_id)
        try:
            return app.state.capability_lifecycle.get(principal.tenant_id, capability_id, version)
        except CapabilityNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Capability version not found") from exc

    @app.put("/v1/capabilities/{capability_id}/versions/{version}/dependencies")
    def set_capability_dependencies(capability_id: str, version: str, request: CapabilityDependenciesRequest, principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        enforce_authorization(app, principal, "capability.registry", "capability.dependencies.update", capability_id)
        try:
            return app.state.capability_lifecycle.set_dependencies(principal.tenant_id, capability_id, version, request.dependencies, principal.subject_id, request.expected_revision)
        except CapabilityNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except CapabilityLifecycleConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CapabilityDependencyError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/capabilities/{capability_id}/versions/{version}/activate")
    def activate_capability(capability_id: str, version: str, request: CapabilityLifecycleTransitionRequest, principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        enforce_authorization(app, principal, "capability.registry", "capability.activate", capability_id)
        try:
            return app.state.capability_lifecycle.transition(principal.tenant_id, capability_id, version, "active", principal.subject_id, request.reason, request.expected_revision)
        except CapabilityNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except CapabilityLifecycleConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CapabilityDependencyError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/capabilities/{capability_id}/versions/{version}/retire")
    def retire_capability(capability_id: str, version: str, request: CapabilityLifecycleTransitionRequest, principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        enforce_authorization(app, principal, "capability.registry", "capability.retire", capability_id)
        try:
            return app.state.capability_lifecycle.transition(principal.tenant_id, capability_id, version, "retired", principal.subject_id, request.reason, request.expected_revision)
        except CapabilityNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except CapabilityLifecycleConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/capabilities/{capability_id}/versions/{version}/lifecycle/events")
    def capability_lifecycle_events(capability_id: str, version: str, limit: int = Query(default=100, ge=1, le=200), principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        enforce_authorization(app, principal, "capability.registry", "capability.read", capability_id)
        try:
            items = app.state.capability_lifecycle.list_events(principal.tenant_id, capability_id, version, limit)
        except CapabilityNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"items": items, "count": len(items)}

    @app.post(
        "/v1/capabilities/{capability_id}/versions/{version}/invocations",
        status_code=status.HTTP_202_ACCEPTED,
    )
    def submit_capability_invocation(
        capability_id: str,
        version: str,
        request: CapabilityInvocationRequest,
        idempotency_key: str = Header(alias="Idempotency-Key"),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            artifact = app.state.capabilities.get(
                capability_id, version, principal.tenant_id
            )
        except CapabilityNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Capability version not found") from exc

        contract = artifact.contract
        try:
            app.state.capability_lifecycle.resolve(principal.tenant_id, capability_id, version)
        except CapabilityNotFoundError as exc:
            raise HTTPException(status_code=409, detail="Capability version is not active or its dependencies are unavailable") from exc
        permission = contract.get("permission_profile", {})
        actions = permission.get("actions", [])
        if (
            permission.get("principal_scope") != principal.principal_type
            or len(actions) != 1
            or not isinstance(actions[0], str)
        ):
            raise HTTPException(
                status_code=422,
                detail="Capability invocation requires a matching principal scope and exactly one declared permission action",
            )

        binding = app.state.capability_handler_bindings.get((capability_id, version))
        if binding is None:
            raise HTTPException(
                status_code=503,
                detail="No trusted server handler is configured for this capability version",
            )

        try:
            Draft202012Validator(contract["input_schema"]).validate(request.input)
        except JSONSchemaValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail={"message": "Capability input does not match its contract", "path": list(exc.absolute_path)},
            ) from exc

        enforce_authorization(
            app, principal, capability_id, actions[0], capability_id
        )
        workload_kind, handler_id, handler_version = binding
        try:
            record, created = app.state.execution_jobs.create(
                tenant_id=principal.tenant_id,
                subject_id=principal.subject_id,
                principal_type=principal.principal_type,
                workload_kind=workload_kind,
                handler_id=handler_id,
                handler_version=handler_version,
                workload_ref=f"capability:{capability_id}@{version}",
                workload_hash=artifact.content_hash,
                payload={
                    "capability_id": capability_id,
                    "version": version,
                    "input": request.input,
                },
                idempotency_key=idempotency_key,
            )
        except JobConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        response = dict(record)
        response["created"] = created
        return response

    @app.post("/v1/agents/validate")
    def validate(request: ManifestRequest) -> dict[str, Any]:
        errors = validate_manifest(request.manifest)
        return {"valid": not errors, "errors": errors}

    @app.post("/v1/agents", status_code=status.HTTP_201_CREATED)
    def create_agent(
        request: ManifestRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.registry", "agent.create", request.manifest.get("agent_id", ""))
        errors = validate_manifest(request.manifest)
        if errors:
            raise HTTPException(
                status_code=422,
                detail={"message": "Manifest validation failed", "errors": errors},
            )
        try:
            record, created = app.state.registry.create(request.manifest, tenant_id=principal.tenant_id)
        except VersionConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        response = record_response(record)
        response["created"] = created
        return response

    @app.get("/v1/agents/{agent_id}/versions")
    def list_versions(
        agent_id: str,
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.registry", "agent.read", agent_id)
        records = app.state.registry.list(agent_id, limit=limit, offset=offset, tenant_id=principal.tenant_id)
        return {
            "agent_id": agent_id,
            "items": [record_response(item) for item in records],
            "limit": limit,
            "offset": offset,
        }

    @app.get("/v1/agents/{agent_id}/versions/{version}")
    def get_version(
        agent_id: str, version: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.registry", "agent.read", agent_id)
        try:
            return record_response(app.state.registry.get(agent_id, version, principal.tenant_id))
        except AgentNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post(
        "/v1/agents/{agent_id}/versions/{version}/clone",
        status_code=status.HTTP_201_CREATED,
    )
    def clone_version(
        agent_id: str, version: str, request: CloneRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.registry", "agent.clone", agent_id)
        try:
            source = app.state.registry.get(agent_id, version, principal.tenant_id)
        except AgentNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        candidate = copy.deepcopy(source.manifest)
        forbidden = sorted(set(request.overrides) - MUTABLE_MANIFEST_FIELDS)
        if forbidden:
            raise HTTPException(
                status_code=422,
                detail={
                    "message": "Clone overrides contain immutable or unknown fields",
                    "fields": forbidden,
                },
            )
        candidate["version"] = request.new_version
        candidate = merge_overrides(candidate, request.overrides)
        candidate["provenance"] = copy.deepcopy(candidate["provenance"])
        candidate["provenance"]["origin"] = "derived"
        parent_ref = f"{agent_id}@{version}"
        source_refs = candidate["provenance"].setdefault("source_refs", [])
        if parent_ref not in source_refs:
            source_refs.append(parent_ref)
        errors = validate_manifest(candidate)
        if errors:
            raise HTTPException(
                status_code=422,
                detail={"message": "Cloned manifest is invalid", "errors": errors},
            )
        try:
            record, created = app.state.registry.create(
                candidate, parent_artifact_id=parent_ref, tenant_id=principal.tenant_id
            )
        except VersionConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        response = record_response(record)
        response["created"] = created
        return response

    @app.post(
        "/v1/agents/{agent_id}/versions/{version}/candidates",
        status_code=status.HTTP_201_CREATED,
    )
    def generate_agent_candidate(
        agent_id: str,
        version: str,
        request: CandidateGenerationRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.registry", "agent.clone", agent_id)
        try:
            result = app.state.candidate_generation.generate(
                agent_id,
                version,
                request.candidate_version,
                request.operator_ids,
                request.seed,
                principal.tenant_id,
                principal.subject_id,
            )
        except AgentNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except CandidateConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CandidateValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        response = record_response(result["record"])
        response.update({key: value for key, value in result.items() if key != "record"})
        return response

    @app.post(
        "/v1/agents/{agent_id}/versions/{version}/lessons/{lesson_id}/candidates",
        status_code=status.HTTP_201_CREATED,
    )
    def generate_candidate_from_reviewed_lesson(
        lesson_id: str,
        agent_id: str,
        version: str,
        request: CandidateGenerationRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        """Derive an immutable candidate only from independently reviewed, verified lesson evidence."""
        enforce_authorization(app, principal, "agent.experience", "lesson.review.read", lesson_id)
        enforce_authorization(app, principal, "agent.registry", "agent.clone", agent_id)
        try:
            review = app.state.lesson_reviews.get(lesson_id, principal.tenant_id)
            if review["review_state"] == "rejected":
                raise HTTPException(status_code=409, detail="Rejected lesson cannot seed a candidate")
            if review["review_state"] != "approved_for_candidate_review":
                raise HTTPException(status_code=409, detail="Lesson requires two independent approvals")
            recalled, _ = app.state.experiences.recall_lessons(
                agent_id, principal.tenant_id, limit=100, offset=0
            )
            lesson = next((item for item in recalled if item["lesson_id"] == lesson_id), None)
            if lesson is None:
                raise HTTPException(status_code=404, detail="Lesson not found for this agent and tenant")
            if lesson["agent_version"] != version:
                raise HTTPException(status_code=409, detail="Lesson evidence belongs to a different immutable agent version")
            if lesson["experience_evidence_status"] != "verified":
                raise HTTPException(status_code=409, detail="Lesson lacks verified execution evidence")
            evidence_refs = [
                f"agentman:lesson/{lesson_id}",
                f"agentman:experience/{lesson['experience_id']}",
                f"sha256:experience/{lesson['experience_record_hash']}",
            ]
            result = app.state.candidate_generation.generate(
                agent_id, version, request.candidate_version, request.operator_ids,
                request.seed, principal.tenant_id, principal.subject_id, evidence_refs,
            )
        except AgentNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except CandidateConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CandidateValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        response = record_response(result["record"])
        response.update({key: value for key, value in result.items() if key != "record"})
        response.update({
            "reviewed_lesson_id": lesson_id,
            "review_state": review["review_state"],
            "independent_approval_count": review["approval_count"],
            "source_experience_id": lesson["experience_id"],
            "source_experience_record_hash": lesson["experience_record_hash"],
            "trust_status": "unverified_candidate",
            "promotion_eligible": False,
        })
        return response

    @app.post(
        "/v1/agents/{agent_id}/versions/{version}/executions",
        status_code=status.HTTP_201_CREATED,
    )
    def execute_agent(
        agent_id: str, version: str, request: ExecutionRequest,
        idempotency_key: str = Header(alias="Idempotency-Key"),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.execution", "agent.execute", agent_id)
        try:
            return app.state.executions.execute(
                agent_id, version, request.input, idempotency_key, request.max_output_tokens, principal.tenant_id
            )
        except AgentNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ExecutionPolicyError as exc:
            code = 503 if "Provider is not configured" in str(exc) else 403
            raise HTTPException(status_code=code, detail=str(exc)) from exc
        except ExecutionConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post(
        "/v1/agents/{agent_id}/versions/{version}/jobs",
        status_code=status.HTTP_202_ACCEPTED,
    )
    def submit_execution_job(
        agent_id: str,
        version: str,
        request: ExecutionJobRequest,
        idempotency_key: str = Header(alias="Idempotency-Key"),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.execution", "agent.execute", agent_id)
        try:
            artifact = app.state.registry.get(agent_id, version, principal.tenant_id)
        except AgentNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        model_binding = artifact.manifest.get("model_binding", {})
        handler_id = model_binding.get("provider_id") if isinstance(model_binding, dict) else None
        handlers = [
            entry for entry in app.state.job_handler_allowlist
            if entry[0] == "provider_invocation" and entry[1] == handler_id
        ]
        if len(handlers) != 1:
            raise HTTPException(
                status_code=503,
                detail="No unique trusted durable-job handler is configured for this provider",
            )
        workload_kind, handler_id, handler_version = handlers[0]
        try:
            record, created = app.state.execution_jobs.create(
                tenant_id=principal.tenant_id,
                subject_id=principal.subject_id,
                principal_type=principal.principal_type,
                workload_kind=workload_kind,
                handler_id=handler_id,
                handler_version=handler_version,
                workload_ref=f"{agent_id}@{version}",
                workload_hash=artifact.content_hash,
                payload={"input": request.input, "max_output_tokens": request.max_output_tokens},
                idempotency_key=idempotency_key,
            )
        except JobConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        response = dict(record)
        response["created"] = created
        return response


    @app.post(
        "/v1/agents/{agent_id}/jobs",
        status_code=status.HTTP_202_ACCEPTED,
    )
    def submit_active_agent_execution_job(
        agent_id: str,
        request: ExecutionJobRequest,
        idempotency_key: str = Header(alias="Idempotency-Key"),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        """Admit a durable job pinned to the tenant's current immutable active version."""
        enforce_authorization(app, principal, "agent.execution", "agent.execute", agent_id)
        try:
            active = app.state.candidate_promotions.resolve_active(agent_id, principal.tenant_id)
        except CandidatePromotionNotFoundError as exc:
            raise HTTPException(status_code=404, detail="No active agent version is registered") from exc
        except CandidatePromotionConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CandidatePromotionValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        model_binding = active["manifest"].get("model_binding")
        if not isinstance(model_binding, dict):
            raise HTTPException(status_code=422, detail="Active agent has no valid model binding")
        handler_id = model_binding.get("provider_id")
        if not isinstance(handler_id, str) or not handler_id:
            raise HTTPException(status_code=422, detail="Active agent provider binding is invalid")
        handlers = [
            entry for entry in app.state.job_handler_allowlist
            if entry[0] == "provider_invocation" and entry[1] == handler_id
        ]
        if len(handlers) != 1:
            raise HTTPException(
                status_code=503,
                detail="No unique trusted durable-job handler is configured for the active provider",
            )
        workload_kind, trusted_handler_id, handler_version = handlers[0]
        try:
            record, created = app.state.execution_jobs.create(
                tenant_id=principal.tenant_id,
                subject_id=principal.subject_id,
                principal_type=principal.principal_type,
                workload_kind=workload_kind,
                handler_id=trusted_handler_id,
                handler_version=handler_version,
                workload_ref=f"{agent_id}@{active['version']}",
                workload_hash=active["content_hash"],
                payload={"input": request.input, "max_output_tokens": request.max_output_tokens},
                idempotency_key=idempotency_key,
            )
        except JobConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        response = dict(record)
        response.update({
            "created": created,
            "active_version": active["version"],
            "active_content_hash": active["content_hash"],
            "version_resolution": "tenant_scoped_active_pointer",
        })
        return response

    @app.get("/v1/execution-jobs/{job_id}")
    def get_execution_job(
        job_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            record = app.state.execution_jobs.get(job_id, principal.tenant_id)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Execution job not found") from exc
        agent_id = record["workload_ref"].split("@", 1)[0]
        enforce_authorization(app, principal, "agent.execution", "execution.read", agent_id)
        return record

    @app.get("/v1/execution-jobs/{job_id}/events")
    def list_execution_job_events(
        job_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            record = app.state.execution_jobs.get(job_id, principal.tenant_id)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Execution job not found") from exc
        agent_id = record["workload_ref"].split("@", 1)[0]
        enforce_authorization(app, principal, "agent.execution", "execution.read", agent_id)
        return {"items": app.state.execution_jobs.list_events(job_id, principal.tenant_id)}

    @app.post("/v1/execution-jobs/{job_id}/cancel")
    def cancel_execution_job(
        job_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            record = app.state.execution_jobs.get(job_id, principal.tenant_id)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Execution job not found") from exc
        agent_id = record["workload_ref"].split("@", 1)[0]
        enforce_authorization(app, principal, "agent.execution", "agent.execute", agent_id)
        try:
            return app.state.execution_jobs.request_cancel(
                job_id, principal.tenant_id, principal.subject_id
            )
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Execution job not found") from exc

    @app.post("/internal/v1/execution-jobs/claim")
    def claim_execution_job(
        request: WorkerClaimRequest,
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        require_job_worker(authorization)
        return {"job": app.state.execution_jobs.claim(request.worker_id, request.lease_seconds)}

    @app.post("/internal/v1/execution-jobs/recover")
    def recover_execution_jobs(
        request: WorkerRecoveryRequest,
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, int]:
        require_job_worker(authorization)
        return app.state.execution_jobs.recover_expired_leases(request.supervisor_id)

    @app.post("/internal/v1/execution-jobs/{job_id}/start")
    def start_execution_job(
        job_id: str,
        request: WorkerLeaseRequest,
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        require_job_worker(authorization)
        try:
            return app.state.execution_jobs.start(
                job_id, request.tenant_id, request.worker_id, request.lease_token
            )
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Execution job not found") from exc
        except JobLeaseError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/internal/v1/execution-jobs/{job_id}/heartbeat")
    def heartbeat_execution_job(
        job_id: str,
        request: WorkerLeaseRequest,
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        require_job_worker(authorization)
        try:
            expiry = app.state.execution_jobs.heartbeat(
                job_id, request.tenant_id, request.worker_id, request.lease_token
            )
            return {"lease_expires_at": expiry}
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Execution job not found") from exc
        except JobLeaseError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/internal/v1/execution-jobs/{job_id}/cancelled")
    def confirm_execution_job_cancel(
        job_id: str,
        request: WorkerCancelConfirmRequest,
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        require_job_worker(authorization)
        try:
            return app.state.execution_jobs.confirm_cancel(
                job_id, request.tenant_id, request.actor_id,
                request.worker_id, request.lease_token,
            )
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Execution job not found") from exc
        except JobLeaseError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except JobConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/internal/v1/execution-jobs/{job_id}/complete")
    def complete_execution_job(
        job_id: str,
        request: WorkerCompleteRequest,
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        require_job_worker(authorization)
        try:
            return app.state.execution_jobs.complete(
                job_id, request.tenant_id, request.worker_id,
                request.lease_token, request.result,
            )
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Execution job not found") from exc
        except JobLeaseError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/internal/v1/execution-jobs/{job_id}/fail")
    def fail_execution_job(
        job_id: str,
        request: WorkerFailRequest,
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        require_job_worker(authorization)
        try:
            return app.state.execution_jobs.fail(
                job_id, request.tenant_id, request.worker_id,
                request.lease_token, request.error_code,
            )
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Execution job not found") from exc
        except JobLeaseError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/executions/{execution_id}")
    def get_execution(
        execution_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            record = app.state.executions.get(execution_id, principal.tenant_id)
            enforce_authorization(app, principal, "agent.execution", "execution.read", record["agent_id"])
            return record
        except ExecutionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/v1/evaluation-profiles/validate")
    def validate_profile(request: EvaluationProfileRequest) -> dict[str, Any]:
        errors = validate_evaluation_profile(request.profile)
        return {"valid": not errors, "errors": errors}

    @app.post("/v1/evaluation-profiles", status_code=status.HTTP_201_CREATED)
    def create_profile(
        request: EvaluationProfileRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "evaluation.profile", "profile.create", request.profile.get("profile_id", ""))
        errors = validate_evaluation_profile(request.profile)
        if errors:
            raise HTTPException(
                status_code=422,
                detail={"message": "Evaluation profile validation failed", "errors": errors},
            )
        try:
            record, created = app.state.evaluations.create_profile(request.profile, principal.tenant_id)
        except EvaluationProfileConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        record["created"] = created
        return record

    @app.get("/v1/evaluation-profiles/{profile_id}/versions")
    def list_profile_versions(
        profile_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "evaluation.profile", "profile.read", profile_id)
        records = app.state.evaluations.list_profile_versions(profile_id, principal.tenant_id)
        return {"profile_id": profile_id, "items": records}

    @app.get("/v1/evaluation-profiles/{profile_id}/versions/{profile_version}")
    def get_profile(
        profile_id: str, profile_version: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "evaluation.profile", "profile.read", profile_id)
        try:
            return app.state.evaluations.get_profile(profile_id, profile_version, principal.tenant_id)
        except EvaluationProfileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post(
        "/v1/agents/{agent_id}/versions/{version}/evaluations",
        status_code=status.HTTP_201_CREATED,
    )
    def evaluate_agent_version(
        agent_id: str, version: str, request: EvaluationRunRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.evaluation", "evaluation.create", agent_id)
        enforce_authorization(
            app, principal, "evaluation.profile", "profile.read", request.profile_id
        )
        try:
            app.state.registry.get(agent_id, version, principal.tenant_id)
        except AgentNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        try:
            return app.state.evaluations.create_run(
                agent_id,
                version,
                request.profile_id,
                request.profile_version,
                [item.model_dump() for item in request.results],
                principal.tenant_id,
            )
        except EvaluationProfileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post(
        "/v1/agents/{agent_id}/versions/{version}/evaluations/execute",
        status_code=status.HTTP_201_CREATED,
    )
    def execute_agent_evaluation(
        agent_id: str,
        version: str,
        request: EvaluationExecutionRequest,
        idempotency_key: str = Header(alias="Idempotency-Key"),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        """Run pinned profile cases through the configured provider and score recorded outputs."""
        if not idempotency_key.strip() or len(idempotency_key) > 128:
            raise HTTPException(
                status_code=422,
                detail="Idempotency-Key must contain 1 to 128 characters",
            )
        enforce_authorization(app, principal, "agent.execution", "agent.execute", agent_id)
        enforce_authorization(app, principal, "agent.evaluation", "evaluation.create", agent_id)
        enforce_authorization(
            app, principal, "evaluation.profile", "profile.read", request.profile_id
        )
        try:
            artifact = app.state.registry.get(agent_id, version, principal.tenant_id)
            profile_record = app.state.evaluations.get_profile(
                request.profile_id, request.profile_version, principal.tenant_id
            )
        except AgentNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except EvaluationProfileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        profile = profile_record["profile"]
        cases = profile.get("cases", [])
        if not isinstance(cases, list) or not 1 <= len(cases) <= 100:
            raise HTTPException(
                status_code=422,
                detail="Execution-backed evaluations require 1 to 100 cases",
            )
        if artifact.manifest.get("tools"):
            raise HTTPException(
                status_code=403,
                detail=(
                    "Tool-enabled agents cannot be evaluated until trusted tool execution "
                    "is available"
                ),
            )
        if any(not isinstance(case, dict) or "input" not in case for case in cases):
            raise HTTPException(
                status_code=422, detail="Every evaluation case must define an input"
            )

        workload_definition = {
            "profile_id": request.profile_id,
            "profile_version": request.profile_version,
            "profile_content_hash": profile_record["content_hash"],
            "cases": [{"case_id": case["case_id"], "input": case["input"]} for case in cases],
        }
        workload_hash = hashlib.sha256(
            json.dumps(workload_definition, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=False, allow_nan=False).encode()
        ).hexdigest()
        submitted_results: list[dict[str, Any]] = []
        case_evidence: list[dict[str, Any]] = []
        for case in cases:
            case_id = case["case_id"]
            input_hash = hashlib.sha256(
                json.dumps({"input": case["input"]}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False, allow_nan=False).encode()
            ).hexdigest()
            case_key = hashlib.sha256(
                f"{idempotency_key}:{principal.tenant_id}:{agent_id}:{artifact.content_hash}:"
                f"{profile_record['content_hash']}:{case_id}".encode()
            ).hexdigest()
            try:
                execution = app.state.executions.execute(
                    agent_id,
                    version,
                    case["input"],
                    case_key,
                    request.max_output_tokens,
                    principal.tenant_id,
                )
            except ExecutionPolicyError as exc:
                code = 503 if "Provider is not configured" in str(exc) else 403
                raise HTTPException(status_code=code, detail=str(exc)) from exc
            except ExecutionConflictError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except ProviderError as exc:
                raise HTTPException(
                    status_code=502, detail="Configured provider execution failed"
                ) from exc
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            if execution["status"] != "completed" or not isinstance(execution.get("result"), dict):
                raise HTTPException(
                    status_code=502,
                    detail="Provider execution did not complete successfully",
                )
            executed = execution["result"]
            usage = executed.get("usage", {})
            cost = usage.get("cost_usd") if isinstance(usage, dict) else None
            latency = executed.get("latency_ms")
            if cost is None or latency is None:
                raise HTTPException(
                    status_code=503,
                    detail=(
                        "Provider execution lacks recorded cost or latency; "
                        "evaluation fails closed"
                    ),
                )
            submitted_results.append({
                "case_id": case_id,
                "output": executed.get("output"),
                "latency_ms": latency,
                "cost_usd": cost,
            })
            case_evidence.append({
                "case_id": case_id,
                "execution_id": execution["execution_id"],
                "input_hash": input_hash,
                "output_hash": hashlib.sha256(
                    json.dumps(
                        {"output": executed.get("output")}, sort_keys=True,
                        separators=(",", ":"), ensure_ascii=False, allow_nan=False,
                    ).encode()
                ).hexdigest(),
                "provider_id": executed.get("provider_id"),
                "model_id": executed.get("model_id"),
                "latency_ms": latency,
                "cost_usd": cost,
            })

        execution_evidence = {
            "source": "server_execution_records",
            "agent_content_hash": artifact.content_hash,
            "profile_content_hash": profile_record["content_hash"],
            "workload_hash": workload_hash,
            "case_executions": case_evidence,
        }
        try:
            return app.state.evaluations.create_run(
                agent_id,
                version,
                request.profile_id,
                request.profile_version,
                submitted_results,
                principal.tenant_id,
                execution_evidence=execution_evidence,
            )
        except EvaluationProfileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/evaluations/{run_id}")
    def get_evaluation_run(
        run_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            record = app.state.evaluations.get_run(run_id, principal.tenant_id)
            enforce_authorization(app, principal, "agent.evaluation", "evaluation.read", record["agent_id"])
            return record
        except EvaluationRunNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/v1/agents/{agent_id}/versions/{version}/evaluations")
    def list_evaluations(
        agent_id: str, version: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.evaluation", "evaluation.read", agent_id)
        try:
            app.state.registry.get(agent_id, version, principal.tenant_id)
        except AgentNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        runs = app.state.evaluations.list_agent_runs(agent_id, version, principal.tenant_id)
        return {"agent_id": agent_id, "agent_version": version, "items": runs}



    @app.post("/v1/agent-experiences", status_code=status.HTTP_201_CREATED)
    def create_agent_experience(
        request: ExperienceRecordRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "agent.experience", "experience.create", "tenant-experience"
        )
        try:
            record, created = app.state.experiences.record(
                request.execution_id, request.evaluation_run_id, request.workload_ref,
                request.workload_hash, principal.tenant_id, principal.subject_id,
            )
            response = dict(record)
            response["created"] = created
            return response
        except ExperienceNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ExperienceConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ExperienceValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/agents/{agent_id}/experiences")
    def list_agent_experiences(
        agent_id: str,
        profile_id: str | None = None,
        profile_version: str | None = None,
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.experience", "experience.read", agent_id)
        try:
            items = app.state.experiences.list_for_agent(
                agent_id, principal.tenant_id, profile_id, profile_version, limit, offset
            )
            return {"agent_id": agent_id, "items": items, "limit": limit, "offset": offset}
        except ExperienceValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/agent-experiences/{experience_id}/lessons", status_code=status.HTTP_201_CREATED)
    def create_learning_lesson(
        experience_id: str,
        request: LearningLessonRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            experience = app.state.experiences.get(experience_id, principal.tenant_id)
            enforce_authorization(
                app, principal, "agent.experience", "lesson.create", experience["agent_id"]
            )
            record, created = app.state.experiences.create_lesson(
                experience_id, request.lesson_type, request.statement,
                request.evidence_refs, request.source_kind, request.extractor_version,
                request.confidence, principal.tenant_id, principal.subject_id,
            )
            response = dict(record)
            response["created"] = created
            return response
        except ExperienceNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ExperienceValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/agent-experiences/{experience_id}/learn", status_code=status.HTTP_201_CREATED)
    def derive_learning_lessons(
        experience_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        """Create evidence-linked lesson proposals without mutating executable artifacts."""
        try:
            experience = app.state.experiences.get(experience_id, principal.tenant_id)
            enforce_authorization(
                app, principal, "agent.experience", "lesson.create", experience["agent_id"]
            )
            proposals = derive_experience_lessons(experience)
            items = []
            created_count = 0
            for proposal in proposals:
                record, created = app.state.experiences.create_lesson(
                    experience_id, proposal["lesson_type"], proposal["statement"],
                    [experience_id], "deterministic_rule", proposal["extractor_version"],
                    proposal["confidence"], principal.tenant_id, principal.subject_id,
                )
                items.append({**record, "created": created})
                created_count += int(created)
            return {
                "experience_id": experience_id,
                "extractor_version": "deterministic-evaluation/1.0.0",
                "items": items,
                "created_count": created_count,
                "replayed_count": len(items) - created_count,
                "promotion_eligible": False,
            }
        except ExperienceNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ExperienceConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ExperienceValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/agent-experiences/{experience_id}/lessons")
    def list_learning_lessons(
        experience_id: str,
        limit: int = Query(default=50, ge=1, le=100),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            experience = app.state.experiences.get(experience_id, principal.tenant_id)
            enforce_authorization(
                app, principal, "agent.experience", "lesson.read", experience["agent_id"]
            )
            enforce_authorization(
                app, principal, "agent.experience", "experience.read", experience["agent_id"]
            )
            return {"items": app.state.experiences.list_lessons(
                experience_id, principal.tenant_id, limit
            )}
        except ExperienceNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ExperienceValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/agents/{agent_id}/memory/lessons")
    def recall_agent_lessons(
        agent_id: str,
        tags: Annotated[list[str] | None, Query()] = None,
        search: str | None = Query(default=None, max_length=128),
        min_confidence: float = Query(default=0.0, ge=0.0, le=1.0),
        profile_id: str | None = Query(default=None, max_length=128),
        profile_version: str | None = Query(default=None, max_length=128),
        limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        """Recall evidence-linked lessons without treating proposals as trusted instructions."""
        tags = tags or []
        enforce_authorization(
            app, principal, "agent.experience", "lesson.read", agent_id
        )
        enforce_authorization(
            app, principal, "agent.experience", "experience.read", agent_id
        )
        try:
            items, total = app.state.experiences.recall_lessons(
                agent_id, principal.tenant_id, tags, search, min_confidence,
                profile_id, profile_version, limit, offset,
            )
            return {
                "agent_id": agent_id,
                "items": items,
                "total": total,
                "limit": limit,
                "offset": offset,
                "memory_status": "proposed_non_authoritative",
                "promotion_eligible": False,
            }
        except ExperienceValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/agent-lessons/{lesson_id}/reviews", status_code=status.HTTP_201_CREATED)
    def review_learning_lesson(
        lesson_id: str,
        request: LessonReviewRequest,
        idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=128),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        """Record an independent human review without promoting or mutating a lesson."""
        enforce_authorization(app, principal, "agent.experience", "lesson.review", lesson_id)
        try:
            result = app.state.lesson_reviews.review(
                lesson_id, principal.tenant_id, principal.subject_id,
                request.decision, request.reason, idempotency_key,
            )
            return result
        except LessonReviewNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Lesson not found") from exc
        except LessonReviewConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except LessonReviewValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/agent-lessons/{lesson_id}/reviews")
    def get_learning_lesson_reviews(
        lesson_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        """Read tenant-scoped review history and its non-promotional quorum state."""
        enforce_authorization(app, principal, "agent.experience", "lesson.review.read", lesson_id)
        try:
            return app.state.lesson_reviews.get(lesson_id, principal.tenant_id)
        except LessonReviewNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Lesson not found") from exc
        except LessonReviewValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/cognitive-runs", status_code=status.HTTP_201_CREATED)
    def create_cognitive_run(
        request: CognitiveRunRequest,
        idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=256),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        if "@" not in request.agent_ref:
            raise HTTPException(status_code=422, detail="agent_ref must identify an immutable agent version")
        agent_id, agent_version = request.agent_ref.rsplit("@", 1)
        if not agent_id or not agent_version:
            raise HTTPException(status_code=422, detail="agent_ref must identify an immutable agent version")
        enforce_authorization(
            app, principal, "agent.cognition", "cognition.run.create", agent_id
        )
        try:
            agent = app.state.registry.get(agent_id, agent_version, principal.tenant_id)
            run, event, created = app.state.cognitive_runs.create_run(
                request.goal_ref, request.agent_ref, agent.agent_id, agent.version,
                agent.content_hash, principal.tenant_id, principal.subject_id, idempotency_key,
            )
            return {"run": run, "initial_event": event, "created": created}
        except AgentNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except CognitiveRunConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CognitiveRunValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/cognitive-runs/{run_id}")
    def get_cognitive_run(
        run_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            run = app.state.cognitive_runs.get_run(run_id, principal.tenant_id)
            enforce_authorization(
                app, principal, "agent.cognition", "cognition.run.read", run["agent_id"]
            )
            return run
        except CognitiveRunNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/v1/cognitive-runs/{run_id}/events")
    def list_cognitive_run_events(
        run_id: str,
        after_sequence: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=200),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            run = app.state.cognitive_runs.get_run(run_id, principal.tenant_id)
            enforce_authorization(
                app, principal, "agent.cognition", "cognition.run.read", run["agent_id"]
            )
            items = app.state.cognitive_runs.list_events(
                run_id, principal.tenant_id, after_sequence, limit
            )
            return {"run_id": run_id, "items": items, "limit": limit, "after_sequence": after_sequence}
        except CognitiveRunNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except CognitiveRunValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/cognitive-runs/{run_id}/events", status_code=status.HTTP_201_CREATED)
    def append_cognitive_run_event(
        run_id: str,
        request: CognitiveEventRequest,
        idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=256),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            run = app.state.cognitive_runs.get_run(run_id, principal.tenant_id)
            enforce_authorization(
                app, principal, "agent.cognition", "cognition.event.append", run["agent_id"]
            )
            event, created = app.state.cognitive_runs.append_event(
                run_id, request.model_dump(exclude_none=True), principal.tenant_id,
                principal.subject_id, idempotency_key,
            )
            return {"event": event, "created": created}
        except CognitiveRunNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except CognitiveRunConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CognitiveRunValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/cognitive-runs/{run_id}/context", status_code=status.HTTP_201_CREATED)
    def assemble_cognitive_context(
        run_id: str,
        request: CognitiveContextRequest,
        idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=256),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            run = app.state.cognitive_runs.get_run(run_id, principal.tenant_id)
            enforce_authorization(
                app, principal, "agent.cognition", "cognition.context.assemble", run["agent_id"]
            )
            enforce_authorization(
                app, principal, "enterprise.context", "context.entity.read", "tenant-context"
            )
            enforce_authorization(
                app, principal, "enterprise.context", "context.relationship.read", "tenant-context"
            )
            enforce_authorization(
                app, principal, "enterprise.context", "context.evidence.read", "tenant-context"
            )
            if request.entity_ids is not None and request.search is not None:
                raise HTTPException(status_code=422, detail="Specify entity_ids or search, not both")
            assembled = app.state.context_assembly.assemble(
                principal.tenant_id,
                entity_ids=request.entity_ids,
                search=request.search,
                include_inferences=request.include_inferences,
                limit=request.limit,
            )
            packet = assembled["packet"]
            memory_packet = {
                "status": "not_requested",
                "authority": "none",
                "promotion_eligible": False,
                "items": [],
                "total": 0,
            }
            if request.include_proposed_lessons:
                enforce_authorization(
                    app, principal, "agent.experience", "lesson.read", run["agent_id"]
                )
                enforce_authorization(
                    app, principal, "agent.experience", "experience.read", run["agent_id"]
                )
                lessons, memory_total = app.state.experiences.recall_lessons(
                    run["agent_id"], principal.tenant_id,
                    request.memory_tags, request.memory_search,
                    0.0, None, None, request.memory_limit, 0,
                )
                memory_items = []
                for lesson in lessons:
                    if lesson.get("status") != "proposed":
                        continue
                    if lesson.get("agent_id") != run["agent_id"]:
                        continue
                    memory_items.append({
                        "lesson_id": lesson["lesson_id"],
                        "experience_id": lesson["experience_id"],
                        "lesson_type": lesson["lesson_type"],
                        "statement": lesson["statement"],
                        "confidence": lesson["confidence"],
                        "agent_version": lesson["agent_version"],
                        "agent_content_hash": lesson["agent_content_hash"],
                        "experience_record_hash": lesson["experience_record_hash"],
                        "experience_evidence_status": lesson["experience_evidence_status"],
                        "created_at": lesson["created_at"],
                        "status": "proposed_non_authoritative",
                    })
                memory_packet = {
                    "status": "proposed_non_authoritative",
                    "authority": "evidence_only_not_instructions",
                    "promotion_eligible": False,
                    "items": memory_items,
                    "total": memory_total,
                }
            event_input = {
                "stage": "context",
                "event_type": "context.assembled",
                "evidence_status": "unverified",
                "input_refs": [item["entity_id"] for item in packet["entities"]],
                "output_refs": [
                    assembled["snapshot_ref"],
                    *[f"lesson:{item['lesson_id']}" for item in memory_packet["items"]],
                ],
                "evidence_refs": [item["evidence_id"] for item in packet["evidence"]],
                "payload": {
                    "context_snapshot_ref": assembled["snapshot_ref"],
                    "context_content_hash": assembled["content_hash"],
                    "context_snapshot": packet,
                    "memory_context": memory_packet,
                },
            }
            event, created = app.state.cognitive_runs.append_event(
                run_id, event_input, principal.tenant_id, principal.subject_id, idempotency_key
            )
            return {
                "snapshot_ref": assembled["snapshot_ref"],
                "content_hash": assembled["content_hash"],
                "byte_length": assembled["byte_length"],
                "snapshot": packet,
                "memory_context": memory_packet,
                "event": event,
                "created": created,
            }
        except ContextAssemblyValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ContextNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except CognitiveRunNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except CognitiveRunConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CognitiveRunValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/agent-experiment-comparisons", status_code=status.HTTP_201_CREATED)
    def create_agent_experiment_comparison(
        request: ExperimentComparisonRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "agent.experiment", "experiment.compare", request.agent_id
        )
        try:
            record, created = app.state.experiment_comparisons.compare(
                agent_id=request.agent_id,
                parent_version=request.parent_version,
                candidate_version=request.candidate_version,
                parent_evaluation_run_id=request.parent_evaluation_run_id,
                candidate_evaluation_run_id=request.candidate_evaluation_run_id,
                workload_ref=request.workload_ref,
                workload_hash=request.workload_hash,
                tenant_id=principal.tenant_id,
                actor_id=principal.subject_id,
            )
            response = dict(record)
            response["created"] = created
            return response
        except ExperimentComparisonNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ExperimentComparisonConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ExperimentComparisonValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/agent-experiment-comparisons/{comparison_id}/promotion", status_code=status.HTTP_201_CREATED)
    def request_candidate_promotion(
        comparison_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            comparison = app.state.experiment_comparisons.get(comparison_id, principal.tenant_id)
        except ExperimentComparisonNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        enforce_authorization(app, principal, "agent.experiment", "promotion.request", comparison["agent_id"])
        try:
            record, created = app.state.candidate_promotions.request(
                comparison_id, principal.tenant_id, principal.subject_id
            )
            return {**record, "created": created}
        except CandidatePromotionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except CandidatePromotionConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CandidatePromotionValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/agent-candidate-promotions/{promotion_id}/reviews")
    def review_candidate_promotion(
        promotion_id: str,
        request: CandidatePromotionReviewRequest,
        idempotency_key: str = Header(alias="Idempotency-Key"),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            current = app.state.candidate_promotions.get(promotion_id, principal.tenant_id)
        except CandidatePromotionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        enforce_authorization(app, principal, "agent.experiment", "promotion.review", current["agent_id"])
        try:
            return app.state.candidate_promotions.review(
                promotion_id, principal.tenant_id, principal.subject_id,
                request.decision, request.reason, idempotency_key,
            )
        except CandidatePromotionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except CandidatePromotionConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CandidatePromotionValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/agent-candidate-promotions/{promotion_id}")
    def get_candidate_promotion(
        promotion_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            record = app.state.candidate_promotions.get(promotion_id, principal.tenant_id)
        except CandidatePromotionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        enforce_authorization(app, principal, "agent.experiment", "promotion.read", record["agent_id"])
        return record

    @app.get("/v1/agents/{agent_id}/active-version")
    def get_active_agent_version(
        agent_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.registry", "agent.read", agent_id)
        try:
            return app.state.candidate_promotions.active(agent_id, principal.tenant_id)
        except CandidatePromotionNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Active version has not been established") from exc

    @app.get("/v1/agent-experiment-comparisons/{comparison_id}")
    def get_agent_experiment_comparison(
        comparison_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        try:
            record = app.state.experiment_comparisons.get(comparison_id, principal.tenant_id)
            enforce_authorization(
                app, principal, "agent.experiment", "experiment.read", record["agent_id"]
            )
            return record
        except ExperimentComparisonNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/v1/fitness/selection")
    def select_fitness_candidates(
        profile_id: str,
        profile_version: str,
        min_samples: int = Query(default=3, ge=1, le=1000),
        limit: int = Query(default=50, ge=1, le=100),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "agent.experience", "fitness.select", profile_id
        )
        try:
            items = app.state.experiences.select_fitness(
                profile_id, profile_version, principal.tenant_id, min_samples, limit
            )
            return {
                "profile_id": profile_id, "profile_version": profile_version,
                "min_samples": min_samples, "items": items,
            }
        except ExperienceNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ExperienceValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post(
        "/v1/enterprise-discovery/postgresql/connectors",
        status_code=status.HTTP_201_CREATED,
    )
    def register_postgresql_connector(
        request: PostgreSQLConnectorRegistrationRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.discovery", "connector.register",
            request.connector_id,
        )
        try:
            return app.state.postgresql_connectors.register(
                principal.tenant_id, request.connector_id, request.source_ref,
                request.key_id, request.public_key, principal.subject_id,
            )
        except ContextConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/enterprise-discovery/postgresql/connectors")
    def list_postgresql_connectors(
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.discovery", "connector.read", "tenant-connectors"
        )
        return {"items": app.state.postgresql_connectors.list_connectors(principal.tenant_id)}

    @app.post(
        "/v1/enterprise-discovery/postgresql/connectors/{connector_id}/keys",
        status_code=status.HTTP_201_CREATED,
    )
    def rotate_postgresql_connector_key(
        connector_id: str,
        request: PostgreSQLConnectorKeyRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.discovery", "connector.rotate_key", connector_id
        )
        try:
            return app.state.postgresql_connectors.add_key(
                principal.tenant_id, connector_id, request.key_id,
                request.public_key, principal.subject_id,
            )
        except ContextNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ContextConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post(
        "/v1/enterprise-discovery/postgresql/connectors/{connector_id}/keys/{key_id}/revoke",
    )
    def revoke_postgresql_connector_key(
        connector_id: str,
        key_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.discovery", "connector.revoke_key", connector_id
        )
        try:
            return app.state.postgresql_connectors.revoke_key(
                principal.tenant_id, connector_id, key_id, principal.subject_id
            )
        except ContextNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ContextConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/enterprise-discovery/postgresql/snapshots/ingest", status_code=status.HTTP_201_CREATED)
    def ingest_postgresql_snapshot(
        request: PostgreSQLSnapshotIngestRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.discovery", "discovery.snapshot.ingest", "tenant-context"
        )
        try:
            normalized_source_ref = PostgreSQLSnapshotIngestion._validate_source_ref(
                request.source_ref
            )
            provenance = None
            if request.attestation is not None:
                if request.connector_id is None:
                    raise ContextValidationError(
                        "connector_id is required for signed connector snapshots"
                    )
                key = app.state.postgresql_connectors.get_active_key(
                    principal.tenant_id, request.connector_id,
                    request.attestation.key_id, normalized_source_ref,
                )
                verifier = PostgreSQLProvenanceVerifier(
                    {request.attestation.key_id: key}
                )
                provenance = verifier.verify(
                    request.attestation.model_dump(), request.snapshot,
                    principal.tenant_id, normalized_source_ref,
                )
                provenance["connector_id"] = request.connector_id
            return app.state.postgresql_ingestion.ingest(
                request.snapshot, principal.tenant_id, principal.subject_id,
                normalized_source_ref, provenance,
            )
        except ContextNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ContextConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/companies/generate", status_code=status.HTTP_201_CREATED)
    def generate_company_hierarchy(
        request: CompanyHierarchyRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.context", "company.hierarchy.generate", "company-catalog"
        )
        try:
            return create_company_hierarchy(
                app.state.enterprise_context, principal.tenant_id, principal.subject_id,
                request.model_dump(),
            )
        except ContextConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/companies/{company_id}/agents/generate", status_code=status.HTTP_201_CREATED)
    def generate_company_agents(
        company_id: str,
        request: CompanyAgentFactoryRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.context", "company.agent.generate", company_id
        )
        enforce_authorization(
            app, principal, "agent.registry", "agent.create", company_id
        )
        try:
            return generate_role_agents(
                app.state.enterprise_context, app.state.registry,
                principal.tenant_id, principal.subject_id, company_id,
                request.model_dump(),
            )
        except AgentFactoryError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ContextNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Company not found") from exc
        except VersionConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/v1/agents/{agent_id}/versions/{version}/capability-admissions", status_code=status.HTTP_201_CREATED)
    def propose_agent_capability_admission(agent_id: str, version: str,
        request: AgentCapabilityAdmissionRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.capability", "admission.propose", agent_id)
        enforce_authorization(app, principal, "capability.registry", "capability.read", request.capability_id)
        try:
            record, created = app.state.agent_capability_admissions.propose(
                principal.tenant_id, agent_id, version, request.capability_id,
                request.capability_version, principal.subject_id)
            return {**record, "created": created}
        except AdmissionConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CapabilityNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Capability version not found") from exc
        except AgentNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Agent artifact not found") from exc
        except AdmissionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post(
        "/v1/agents/{agent_id}/versions/{version}/capabilities/{capability_id}/jobs",
        status_code=status.HTTP_202_ACCEPTED,
    )
    def submit_admitted_capability_job(
        agent_id: str,
        version: str,
        capability_id: str,
        request: AgentCapabilityExecutionRequest,
        capability_version: str = Query(..., min_length=1, max_length=128),
        idempotency_key: str = Header(alias="Idempotency-Key"),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.execution", "agent.execute", agent_id)
        try:
            admission = app.state.agent_capability_admissions.resolve_one_for_execution(
                principal.tenant_id, agent_id, version, capability_id, capability_version
            )
            artifact = app.state.registry.get(agent_id, version, principal.tenant_id)
            capability = app.state.capabilities.get(
                capability_id, capability_version, principal.tenant_id
            )
        except AdmissionNotFound as exc:
            raise HTTPException(status_code=403, detail="No approved capability admission exists") from exc
        except (AdmissionConflict, AdmissionError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (AgentNotFoundError, CapabilityNotFoundError) as exc:
            raise HTTPException(status_code=404, detail="Pinned agent or capability artifact not found") from exc

        permission = capability.contract.get("permission_profile", {})
        actions = permission.get("actions", []) if isinstance(permission, dict) else []
        if permission.get("principal_scope") != principal.principal_type or len(actions) != 1:
            raise HTTPException(status_code=403, detail="Capability permission profile does not match this principal")
        enforce_authorization(app, principal, capability_id, actions[0], capability_id)
        try:
            Draft202012Validator(capability.contract["input_schema"]).validate(request.input)
        except JSONSchemaValidationError as exc:
            raise HTTPException(status_code=422, detail={
                "message": "Capability input does not match its immutable schema",
                "path": list(exc.absolute_path),
            }) from exc

        try:
            record, created = app.state.execution_jobs.create(
                tenant_id=principal.tenant_id,
                subject_id=principal.subject_id,
                principal_type=principal.principal_type,
                workload_kind=admission["workload_kind"],
                handler_id=admission["handler_id"],
                handler_version=admission["handler_version"],
                workload_ref=f"{agent_id}@{version}",
                workload_hash=artifact.content_hash,
                payload={
                    "execution_kind": "capability_invocation",
                    "admission_id": admission["admission_id"],
                    "agent_id": agent_id,
                    "agent_version": version,
                    "agent_hash": admission["agent_hash"],
                    "capability_id": capability_id,
                    "capability_version": capability_version,
                    "capability_hash": admission["capability_hash"],
                    "input": request.input,
                },
                idempotency_key=idempotency_key,
                max_attempts=request.max_attempts,
                correlation_id=admission["admission_id"],
            )
        except JobConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {**record, "created": created, "admission_id": admission["admission_id"]}

    @app.get("/v1/agents/{agent_id}/versions/{version}/capability-admissions")
    def list_agent_capability_admissions(
        agent_id: str,
        version: str,
        limit: int = Query(default=100, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=100000),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.capability", "admission.read", agent_id)
        try:
            app.state.registry.get(agent_id, version, principal.tenant_id)
        except AgentNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Agent artifact not found") from exc
        items = app.state.agent_capability_admissions.list_page(
            principal.tenant_id, agent_id, version, limit, offset
        )
        return {
            "items": items,
            "limit": limit,
            "offset": offset,
            "next_offset": offset + limit if len(items) == limit and offset + limit <= 100000 else None,
        }

    @app.post("/v1/agent-capability-admissions/{admission_id}/approve")
    def approve_agent_capability_admission(admission_id: str,
        principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.capability", "admission.approve", admission_id)
        try:
            return app.state.agent_capability_admissions.approve(
                admission_id, principal.tenant_id, principal.subject_id)
        except AdmissionNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (AdmissionConflict, CapabilityNotFoundError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except AdmissionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/v1/agent-capability-admissions/{admission_id}/revoke")
    def revoke_agent_capability_admission(admission_id: str,
        request: AgentCapabilityRevocationRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.capability", "admission.revoke", admission_id)
        try:
            return app.state.agent_capability_admissions.revoke(
                admission_id, principal.tenant_id, principal.subject_id, request.reason)
        except AdmissionNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except AdmissionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/agent-capability-admissions/{admission_id}/events")
    def get_agent_capability_admission_events(
        admission_id: str,
        limit: int = Query(default=100, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=100000),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(app, principal, "agent.capability", "admission.events.read", admission_id)
        try:
            items = app.state.agent_capability_admissions.events_page(
                admission_id, principal.tenant_id, limit, offset
            )
            return {
                "items": items,
                "limit": limit,
                "offset": offset,
                "next_offset": offset + limit if len(items) == limit and offset + limit <= 100000 else None,
            }
        except AdmissionNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/v1/enterprise-context/entities", status_code=status.HTTP_201_CREATED)
    def create_context_entity(
        request: ContextEntityRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.context", "context.entity.create", request.entity_id
        )
        if request.assertion_class == "human_validated":
            enforce_authorization(
                app, principal, "enterprise.context", "context.entity.validate", request.entity_id
            )
        try:
            return app.state.enterprise_context.create_entity(
                request.model_dump(exclude_none=True), principal.tenant_id, principal.subject_id
            )
        except ContextConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post(
        "/v1/enterprise-context/entities/{entity_id}/versions",
        status_code=status.HTTP_201_CREATED,
    )
    def version_context_entity(
        entity_id: str,
        request: ContextEntityVersionRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.context", "context.entity.update", entity_id
        )
        if request.entity.assertion_class == "human_validated":
            enforce_authorization(
                app, principal, "enterprise.context", "context.entity.validate", entity_id
            )
        if request.entity.entity_id != entity_id:
            raise HTTPException(status_code=422, detail="Path entity_id must match entity payload")
        try:
            return app.state.enterprise_context.version_entity(
                request.entity.model_dump(exclude_none=True),
                principal.tenant_id,
                principal.subject_id,
                request.expected_version,
            )
        except ContextNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ContextConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/enterprise-context/entities")
    def query_context_entities(
        entity_type: str | None = None,
        assertion_class: str | None = None,
        search: str | None = None,
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.context", "context.entity.read", "tenant-context"
        )
        try:
            items = app.state.enterprise_context.query_entities(
                principal.tenant_id, entity_type, assertion_class, search, limit, offset
            )
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"items": items, "limit": limit, "offset": offset}

    @app.get("/v1/enterprise-context/entities/{entity_id}")
    def get_context_entity(
        entity_id: str,
        version: int | None = Query(default=None, ge=1),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.context", "context.entity.read", entity_id
        )
        try:
            return app.state.enterprise_context.get_entity(
                entity_id, principal.tenant_id, version
            )
        except ContextNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/v1/enterprise-context/relationships", status_code=status.HTTP_201_CREATED)
    def create_context_relationship(
        request: ContextRelationshipRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.context", "context.relationship.create",
            request.relationship_id,
        )
        if request.assertion_class == "human_validated":
            enforce_authorization(
                app, principal, "enterprise.context", "context.relationship.validate",
                request.relationship_id,
            )
        try:
            return app.state.enterprise_context.create_relationship(
                request.model_dump(exclude_none=True), principal.tenant_id, principal.subject_id
            )
        except ContextNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ContextConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/enterprise-context/relationships")
    def query_context_relationships(
        entity_id: str | None = None,
        relationship_type: str | None = None,
        limit: int = Query(default=100, ge=1, le=200),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        resource_id = entity_id or "tenant-context"
        enforce_authorization(
            app, principal, "enterprise.context", "context.relationship.read", resource_id
        )
        try:
            items = app.state.enterprise_context.query_relationships(
                principal.tenant_id, entity_id, relationship_type, limit
            )
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"items": items}

    @app.post("/v1/enterprise-context/evidence", status_code=status.HTTP_201_CREATED)
    def create_context_evidence(
        request: ContextEvidenceRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.context", "context.evidence.create", request.entity_id
        )
        try:
            return app.state.enterprise_context.create_evidence(
                request.model_dump(exclude_none=True),
                principal.tenant_id,
                principal.subject_id,
            )
        except ContextNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ContextConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post(
        "/v1/enterprise-context/evidence/{evidence_id}/reviews",
        status_code=status.HTTP_201_CREATED,
    )
    def review_context_evidence(
        evidence_id: str,
        request: ContextEvidenceReviewRequest,
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.context", "context.evidence.review", evidence_id
        )
        try:
            return app.state.enterprise_context.review_evidence(
                evidence_id, principal.tenant_id, principal.subject_id,
                request.decision, request.reason, request.confirmed_source_hash,
            )
        except ContextNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ContextConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/enterprise-context/entities/{entity_id}/evidence")
    def query_context_evidence(
        entity_id: str,
        limit: int = Query(default=100, ge=1, le=200),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.context", "context.evidence.read", entity_id
        )
        try:
            return {
                "items": app.state.enterprise_context.query_evidence(
                    entity_id, principal.tenant_id, limit
                )
            }
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/enterprise-context/events")
    def query_context_events(
        since: str | None = None,
        limit: int = Query(default=100, ge=1, le=200),
        principal: Principal = AUTHENTICATED_PRINCIPAL,
    ) -> dict[str, Any]:
        enforce_authorization(
            app, principal, "enterprise.context", "context.event.read", "tenant-context"
        )
        try:
            return {
                "items": app.state.enterprise_context.query_events(
                    principal.tenant_id, since, limit
                )
            }
        except ContextValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return app


app = create_app()
