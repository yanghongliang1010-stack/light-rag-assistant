# =============================================================================
# QA Core 模块说明：backend/app/main.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""NES-AI 前置问答能力独立演示版的 FastAPI 入口。"""

import asyncio
import json
import os
import re
from datetime import date
from hashlib import sha256
from pathlib import Path
from threading import Event, Lock
from time import perf_counter
from urllib.parse import quote
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import (
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint

from app.account_access import list_accounts, requires_admin, update_account
from app.account_history import AccountHistory, HistoryConflict
from app.agent_lifecycle import AgentLifecycleError, AgentLifecycleService
from app.agent_runtime import AgentRuntimeRequest, runtime_from_environment
from app.agent_skill_registry import skill_details_for
from app.ai_metrics import ai_runtime_metrics
from app.auth_registration import (
    TERMS_VERSION,
    RegistrationError,
    RegistrationService,
    account_registration_schema_ready,
    registration_schema_ready,
    registration_settings,
)
from app.auth_service import (
    SESSION_COOKIE_NAME,
    AuthenticationError,
    AuthenticationService,
    service_from_environment,
)
from app.catalog_commerce import CatalogCommerce
from app.catalog_csv import (
    DEFAULT_CATALOG_SOURCE,
    MAX_CATALOG_BYTES,
    PRODUCT_CATALOG_SCHEMA,
    CatalogError,
)
from app.catalog_schemas import CreateCatalogProduct, EditCatalogProduct
from app.catalog_service import CatalogService, catalog_ready
from app.commerce import CommerceStore, catalog_source_from_environment
from app.creative_api import install_creative_api
from app.document_store import MAX_DOCUMENT_BYTES, DocumentStore
from app.domain_services import domain_services_from_environment
from app.execution_records import recorder_from_environment
from app.external_connections import ExternalConnections
from app.feedback_store import (
    FeedbackRecord,
    FeedbackStoreError,
)
from app.feedback_store import (
    store_from_environment as feedback_store_from_environment,
)
from app.import_actions import ImportTaskActionError, ImportTaskActionService
from app.import_admission import (
    ImportAdmissionError,
    ImportSubmission,
)
from app.import_admission import (
    service_from_environment as import_service_from_environment,
)
from app.import_connector_drafts import (
    ImportConnectorDraftError,
    ImportConnectorDraftInput,
    ImportConnectorDraftService,
)
from app.import_connectors import import_capabilities
from app.import_metrics import ImportMetricsService
from app.import_preview import ImportPreviewError, preview_import_files
from app.import_status import ImportStatusService
from app.knowledge_chunking import ChunkingConfig, KnowledgeContentBlock
from app.knowledge_store import (
    KnowledgeBasePublisher,
    KnowledgeDocumentInput,
    KnowledgeStoreError,
    authorized_rag_from_environment,
    knowledge_publisher_from_environment,
)
from app.memory import ConversationMemory
from app.mixed_analysis import MixedAnalysisService
from app.mock_system import mock_system_from_environment, pilot_mock_tools_from_environment
from app.multi_agent_control_plane import (
    AgentDefinition,
    DefinitionState,
    WorkflowDefinition,
    WorkflowStepDefinition,
)
from app.multi_agent_engine import FixedGraphExecutionEngine
from app.multi_agent_recorder import recorder_from_environment as run_recorder_from_environment
from app.multi_agent_store import (
    MultiAgentDefinitionStore,
    MultiAgentStoreError,
    control_plane_from_environment,
    store_from_environment,
)
from app.observability import (
    api_request_metrics,
    configure_private_file_logging_from_environment,
    correlation_context,
    log_event,
    new_correlation_id,
)
from app.office_documents import (
    OfficeContent,
    OfficeDocumentError,
    OfficeDocumentStore,
    content_from_response,
    office_intent,
    provided_content,
    template_content,
)
from app.operational_observability import (
    ImprovementCandidate,
    OperationalAlert,
    OperationalObservabilityError,
)
from app.operational_observability import (
    store_from_environment as observability_store_from_environment,
)
from app.persistent_memory import (
    repository_from_environment as conversation_context_repository_from_environment,
)
from app.pi_rpc_gateway import pi_gateway_from_environment
from app.query_response_cache import CacheBusyError, QueryResponseCache
from app.query_versions import resolve_current_published_data_version
from app.readiness import liveness, readiness
from app.release_gates import (
    ReleaseGateEvaluationError,
    ReleaseGateEvaluator,
    baseline_quality_summary,
    load_evaluation_snapshot,
)
from app.release_governance import (
    ReleaseCandidate,
    ReleaseGovernanceError,
    ReleaseGovernanceStore,
)
from app.release_selector import ReleaseWorkflowSelector
from app.routing import Intent, route_question
from app.schemas import (
    AccountAccessUpdateRequest,
    AccountPreferenceUpdateRequest,
    AccountProfileResponse,
    AccountRegistrationRequest,
    AgentDefinitionResponse,
    AgentDraftCreateRequest,
    AgentEvalBaselineResponse,
    AgentLifecycleBaselineRequest,
    AgentLifecycleCandidateCreateRequest,
    AgentPlanPreviewRequest,
    AgentPlanPreviewResponse,
    AgentRunDetailResponse,
    AgentRunSummaryResponse,
    AgentSkillResponse,
    AgentValidationResponse,
    AiMetricsSnapshotResponse,
    ApiMetricsSnapshotResponse,
    AuthSessionResponse,
    ChatRequest,
    ChatResponse,
    ChatStreamRequest,
    DocumentResponse,
    FeedbackResponse,
    FeedbackStatusUpdateRequest,
    FeedbackSubmitRequest,
    HealthResponse,
    ImportAdmissionResponse,
    ImportCapabilityCatalogResponse,
    ImportCompletedStepResponse,
    ImportConnectorDraftCreateRequest,
    ImportConnectorDraftSummaryResponse,
    ImportMetricsSnapshotResponse,
    ImportPreviewResponse,
    ImportTaskActionResponse,
    ImportTaskStatusResponse,
    ImprovementCandidateActionRequest,
    ImprovementCandidateResponse,
    KnowledgeBasePublishRequest,
    KnowledgeBasePublishResponse,
    KnowledgeBaseVersionSummaryResponse,
    KnowledgeDuplicateCheckRequest,
    KnowledgeDuplicateCheckResponse,
    LivenessResponse,
    LoginRequest,
    MemoryClearResponse,
    MetricEvidenceResponse,
    MultiAgentPlatformStatusResponse,
    OfficeDownloadRequest,
    OfficeTableResponse,
    OperationalAlertAcknowledgeRequest,
    OperationalAlertResponse,
    OperationalTrendPointResponse,
    OrderResponse,
    PersonalHistoryUpdateRequest,
    ProductResponse,
    RagEvidenceResponse,
    ReadinessResponse,
    RegistrationCodeRequest,
    RegistrationCodeResponse,
    RegistrationRequest,
    RegistrationStatusResponse,
    ReleaseActionRequest,
    ReleaseBaselineRequest,
    ReleaseCandidateCreateRequest,
    ReleaseCandidateDetailResponse,
    ReleaseCandidateResponse,
    ReleaseEventResponse,
    ReleaseHealthRequest,
    ReleaseRolloutRequest,
    SessionContextResponse,
    SourceResponse,
    SystemStatusResponse,
    WorkflowDefinitionResponse,
    WorkflowDiffResponse,
    WorkflowDraftCreateRequest,
    WorkflowPublishRequest,
    WorkflowStepResponse,
    WorkflowValidationResponse,
    WriteOperationPreviewRequest,
    WriteOperationPreviewResponse,
)
from app.service import EcommerceAssistant
from app.settings import bailian_rag_status, load_dotenv
from app.structured_metrics import service_from_environment as structured_metrics_from_environment
from app.supervisor_engine import SupervisorExecutionEngine
from app.tool_registry import create_read_only_tool_registry
from app.web_security import https_enabled, issue_csrf_cookie, require_csrf
from app.write_operation_contract import (
    WriteOperationContractError,
    preview_future_write_operation,
)

app = FastAPI(
    title="优点智能AI",
    description="意图路由、只读工具、会话记忆和可降级 RAG。",
    version="1.4.0",
)
MOCK_EXPERIENCE_USER_ID = "mock-local-experience"
load_dotenv()
configure_private_file_logging_from_environment()
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
# 创作与投放复用现有鉴权数据库；按登录服务实际装配延迟取引擎。

creative_service_factory, creative_worker = install_creative_api(
    app, lambda: auth_service.engine if globals().get("auth_service") is not None else None
)
store = DocumentStore(Path("data"))
feedback_store = feedback_store_from_environment()
operational_observability_store = observability_store_from_environment()
mock_system = mock_system_from_environment()
pilot_mock_tools = pilot_mock_tools_from_environment()
tool_mock_system = mock_system or pilot_mock_tools
# Pilot/default 沿用实体与低风险偏好 Memory；公开合成工具 Mock（含已认证
# Pilot 工具 Mock）才保存受限的最近会话片段，供同一浏览器会话理解指代。
conversation_memory = ConversationMemory(
    retain_recent_turns=tool_mock_system is not None,
    context_repository=conversation_context_repository_from_environment(),
)
query_response_cache: QueryResponseCache[ChatResponse] = QueryResponseCache.from_environment(
    serializer=lambda response: response.model_dump_json(),
    deserializer=ChatResponse.model_validate_json,
)
office_documents = OfficeDocumentStore()
commerce_store = (
    tool_mock_system.commerce
    if tool_mock_system is not None
    else CommerceStore(Path("data"), catalog_source=catalog_source_from_environment())
)
commerce_store = CatalogCommerce(
    commerce_store, lambda: _require_catalog(), lambda: globals().get("auth_service") is not None
)
structured_metrics = (
    tool_mock_system.retail_metrics
    if tool_mock_system is not None
    else structured_metrics_from_environment()
)
authorized_rag = (
    tool_mock_system.authorized_rag
    if tool_mock_system is not None
    else authorized_rag_from_environment()
)
knowledge_publisher = knowledge_publisher_from_environment()
domain_services = (
    tool_mock_system.domain_services
    if tool_mock_system is not None
    else domain_services_from_environment()
)
assistant = EcommerceAssistant(
    store,
    commerce_store,
    conversation_memory,
    structured_metrics=structured_metrics,
    finance_metrics=domain_services.finance_metrics if domain_services is not None else None,
    crm_metrics=domain_services.crm_metrics if domain_services is not None else None,
    authorized_rag=authorized_rag,
    mixed_analysis=(
        MixedAnalysisService(structured_metrics, authorized_rag)
        if structured_metrics is not None and authorized_rag is not None
        else None
    ),
    product_performance=tool_mock_system.product_performance
    if tool_mock_system is not None
    else None,
    execution_recorder=recorder_from_environment(),
)
pi_tool_registry = create_read_only_tool_registry(
    commerce=commerce_store,
    structured_metrics=structured_metrics,
    authorized_rag=authorized_rag,
    finance_metrics=domain_services.finance_metrics if domain_services is not None else None,
    crm_metrics=domain_services.crm_metrics if domain_services is not None else None,
    snapshot_services=domain_services.snapshot_services if domain_services is not None else None,
    product_performance=tool_mock_system.product_performance
    if tool_mock_system is not None
    else None,
)
pi_gateway = pi_gateway_from_environment(
    tool_registry=pi_tool_registry,
    memory=conversation_memory,
)
multi_agent_definition_store: MultiAgentDefinitionStore | None = store_from_environment()
multi_agent_control_plane = (
    multi_agent_definition_store.control_plane()
    if multi_agent_definition_store is not None
    else control_plane_from_environment()
)
release_governance_store = (
    ReleaseGovernanceStore(multi_agent_definition_store.engine)
    if multi_agent_definition_store is not None
    else None
)
release_gate_evaluator = ReleaseGateEvaluator(
    control_plane=multi_agent_control_plane,
    tool_registry=pi_tool_registry,
)
release_workflow_selector = (
    ReleaseWorkflowSelector(
        release_store=release_governance_store,
        definition_store=multi_agent_definition_store,
        reviewed_contract_ref_provider=lambda: release_gate_evaluator.reviewed_contract_ref(),
    )
    if release_governance_store is not None and multi_agent_definition_store is not None
    else None
)
agent_lifecycle_service = (
    AgentLifecycleService(
        definition_store=multi_agent_definition_store,
        release_store=release_governance_store,
        reviewed_contract_ref_provider=lambda: release_gate_evaluator.reviewed_contract_ref(),
    )
    if release_governance_store is not None and multi_agent_definition_store is not None
    else None
)
multi_agent_run_recorder = run_recorder_from_environment()
# 仅保存活跃流的随机客户端轮次与取消信号；不保存问题、答案或模型正文。
_active_chat_streams: dict[tuple[str, str], Event] = {}
_active_chat_streams_lock = Lock()


def _reload_engines() -> None:
    """工作流发布后重建固定图与 Supervisor 引擎，使新定义即时生效。"""
    global \
        multi_agent_engine, \
        multi_agent_supervisor_engine, \
        release_gate_evaluator, \
        agent_lifecycle_service, \
        agent_runtime
    release_gate_evaluator = ReleaseGateEvaluator(
        control_plane=multi_agent_control_plane,
        tool_registry=pi_tool_registry,
    )
    if multi_agent_definition_store is not None and release_governance_store is not None:
        agent_lifecycle_service = AgentLifecycleService(
            definition_store=multi_agent_definition_store,
            release_store=release_governance_store,
            reviewed_contract_ref_provider=lambda: release_gate_evaluator.reviewed_contract_ref(),
        )
    if pi_gateway is not None:
        pi_gateway.set_control_plane(multi_agent_control_plane)
    multi_agent_engine = _build_multi_agent_engine(multi_agent_control_plane)
    multi_agent_supervisor_engine = (
        SupervisorExecutionEngine(
            control_plane=multi_agent_control_plane,
            fixed_engine=multi_agent_engine,
            tool_registry=pi_tool_registry,
            memory=conversation_memory,
            recorder=multi_agent_run_recorder,
        )
        if multi_agent_engine is not None
        and os.getenv("QA_CORE_AGENT_RUNTIME", "qa_core").strip().lower() in {"supervisor", "pi"}
        else None
    )
    # API dispatches through this adapter, which holds engine references.  Updating
    # the engine globals alone leaves actual queries on the previous definition.
    agent_runtime = runtime_from_environment(
        assistant,
        pi_gateway=pi_gateway,
        run_recorder=multi_agent_run_recorder,
        multi_agent_engine=multi_agent_engine,
        supervisor_engine=multi_agent_supervisor_engine,
    )
    # Invalidate only after the replacement is ready, so calls made during reload
    # cannot populate the new cache generation using the previous runtime.
    query_response_cache.clear()


def _build_multi_agent_engine(control_plane) -> FixedGraphExecutionEngine | None:
    """显式开关开启时构建固定图引擎；未开启返回 None 保持默认运行时。"""
    if os.getenv("QA_CORE_MULTI_AGENT_ENABLED", "false").strip().lower() != "true":
        return None
    return FixedGraphExecutionEngine(
        control_plane=control_plane,
        structured_metrics=structured_metrics,
        authorized_rag=authorized_rag,
        memory=conversation_memory,
        run_recorder=multi_agent_run_recorder,
        finance_metrics=domain_services.finance_metrics if domain_services is not None else None,
        crm_metrics=domain_services.crm_metrics if domain_services is not None else None,
        snapshot_services=domain_services.snapshot_services
        if domain_services is not None
        else None,
        release_selector=release_workflow_selector,
        agent_release_selector=agent_lifecycle_service,
        # 固定图、Supervisor 与 Pi sidecar 共享同一 Tool Gateway；Agent 权限和
        # 参数校验不能因运行时分支而绕过。
        tool_registry=pi_tool_registry,
    )


multi_agent_engine = _build_multi_agent_engine(multi_agent_control_plane)
if pi_gateway is not None:
    pi_gateway.set_control_plane(multi_agent_control_plane)
multi_agent_supervisor_engine = (
    SupervisorExecutionEngine(
        control_plane=multi_agent_control_plane,
        fixed_engine=multi_agent_engine,
        tool_registry=pi_tool_registry,
        memory=conversation_memory,
        recorder=multi_agent_run_recorder,
    )
    if multi_agent_engine is not None
    and os.getenv("QA_CORE_AGENT_RUNTIME", "qa_core").strip().lower() in {"supervisor", "pi"}
    else None
)
agent_runtime = runtime_from_environment(
    assistant,
    pi_gateway=pi_gateway,
    run_recorder=multi_agent_run_recorder,
    multi_agent_engine=multi_agent_engine,
    supervisor_engine=multi_agent_supervisor_engine,
)
auth_service = service_from_environment()
import_admission = import_service_from_environment()
AUTH_CHECK_TIMEOUT_SECONDS = 10


@app.on_event("shutdown")
def close_pi_tool_bridge() -> None:
    """进程停止时清理仅供 Pi sidecar 使用的本机 Unix Socket。"""
    if pi_gateway is not None:
        pi_gateway.close()


@app.middleware("http")
async def request_context(request: Request, call_next: RequestResponseEndpoint) -> Response:
    """为每个 API 请求建立同一条受控关联链路。"""
    request_id = str(uuid4())
    correlation_id = new_correlation_id()
    request.state.request_id = request_id
    request.state.correlation_id = correlation_id
    started_at = perf_counter()
    with correlation_context(correlation_id):
        try:
            if _requires_authenticated_user(request):
                # 原同步鉴权会在SQL等待期间阻塞事件循环和所有匿名探针。
                # response = _authenticate_api_request(request)
                try:
                    response = await asyncio.wait_for(
                        asyncio.to_thread(_authenticate_api_request, request),
                        timeout=AUTH_CHECK_TIMEOUT_SECONDS,
                    )
                except TimeoutError:
                    response = _error_response(
                        request,
                        status_code=503,
                        detail="登录状态暂时无法验证，请稍后重试。",
                    )
                if response is None:
                    response = await call_next(request)
            else:
                response = await call_next(request)
        except Exception as error:
            response = await unexpected_error(request, error)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Correlation-ID"] = correlation_id
        latency_ms = _elapsed_ms(started_at)
        log_event(
            "request.completed",
            component="api",
            request_id=request_id,
            http_method=request.method,
            route_template=_route_template(request),
            http_status=response.status_code,
            outcome="success" if response.status_code < 400 else "failed",
            latency_ms=latency_ms,
        )
        if _is_api_metric_request(request.url.path):
            api_request_metrics.record(
                endpoint_group=_api_endpoint_group(_route_template(request)),
                status_code=response.status_code,
                latency_ms=latency_ms,
            )
    return response


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    return path if isinstance(path, str) else "unmatched"


def _elapsed_ms(started_at: float) -> int:
    return max(0, round((perf_counter() - started_at) * 1_000))


def _api_endpoint_group(route_template: str) -> str:
    """以代码固定组别聚合 API 指标，不能把 URL 参数作为标签。"""
    if route_template.startswith("/api/v1/health") or route_template in {"/health", "/ready"}:
        return "health"
    if route_template.startswith("/api/v1/auth"):
        return "auth"
    if route_template.startswith("/api/v1/chat") or route_template == "/chat":
        return "chat"
    if route_template.startswith("/api/v1/imports"):
        return "imports"
    if route_template.startswith("/api/v1/knowledge-bases"):
        return "knowledge"
    if route_template.startswith(
        ("/api/v1/agents", "/api/v1/agent-runs", "/api/v1/workflows", "/api/v1/agent-plans")
    ):
        return "agents"
    if route_template.startswith(("/api/v1/products", "/api/v1/orders")):
        return "commerce"
    if route_template.startswith("/api/v1/system"):
        return "system"
    return "other"


def _is_api_metric_request(path: str) -> bool:
    """只统计 API 及其兼容入口，不把页面和静态资源计入 API 指标。"""
    return path.startswith("/api/") or path in {"/health", "/ready", "/chat", "/documents"}


def _requires_authenticated_user(request: Request) -> bool:
    """配置认证数据库后默认保护全部业务 API，只显式放行公开探针和登录。"""
    if auth_service is None:
        return False
    if request.method == "OPTIONS":
        return False
    path = request.url.path.rstrip("/") or "/"
    if path in {
        "/health",
        "/ready",
        "/api/v1/health/live",
        "/api/v1/health/ready",
        "/api/v1/auth/login",
        "/api/v1/auth/registration/status",
        "/api/v1/auth/registration/code",
        "/api/v1/auth/registration",
        "/api/v1/auth/accounts",
    }:
        return False
    return path in {"/chat", "/documents"} or path.startswith("/api/v1/")


def _authenticate_api_request(request: Request) -> Response | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return _error_response(
            request, status_code=status.HTTP_401_UNAUTHORIZED, detail="需要登录。"
        )
    try:
        request.state.user_id = auth_service.authenticated_user(token)  # type: ignore[union-attr]
        identity = auth_service.account_identity(request.state.user_id)
        request.state.role = identity["role"]
        request.state.login_name = identity["login_name"]
    except AuthenticationError:
        return _error_response(
            request,
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录状态无效或已过期，请重新登录。",
        )
    if requires_admin(request.url.path, request.method) and request.state.role != "admin":
        return _error_response(request, status_code=403, detail="此功能仅管理员可使用。")
    return None


def _request_id(request: Request) -> str:
    """异常处理器也能安全取得请求编号。"""
    return str(getattr(request.state, "request_id", uuid4()))


def _correlation_id(request: Request) -> str:
    """导入任务只接收 API 入口生成的随机关联 ID。"""
    return str(getattr(request.state, "correlation_id", new_correlation_id()))


def _error_response(request: Request, *, status_code: int, detail: str) -> JSONResponse:
    request_id = _request_id(request)
    response = JSONResponse(
        status_code=status_code,
        content={"detail": detail, "request_id": request_id},
    )
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(StarletteHTTPException)
async def handled_http_exception(request: Request, error: StarletteHTTPException) -> JSONResponse:
    """将 HTTP 错误统一成不泄露实现细节的用户提示。"""
    if error.status_code >= 500:
        detail = "服务暂时无法完成请求，请稍后重试。"
    elif error.status_code == status.HTTP_404_NOT_FOUND:
        detail = "请求的页面或接口不存在。"
    elif isinstance(error.detail, str):
        detail = error.detail
    else:
        detail = "请求无法完成，请检查后重试。"
    response = _error_response(request, status_code=error.status_code, detail=detail)
    for name, value in (error.headers or {}).items():
        if name.lower() in {"retry-after", "www-authenticate"}:
            response.headers[name] = value
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, _: RequestValidationError) -> JSONResponse:
    """不向页面返回字段结构、值或框架校验细节。"""
    return _error_response(
        request,
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail="请求参数不符合要求，请检查后重试。",
    )


@app.exception_handler(CacheBusyError)
async def cache_capacity_error(request: Request, _: CacheBusyError) -> JSONResponse:
    response = _error_response(
        request,
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="请求处理中，请稍后重试。",
    )
    response.headers["Retry-After"] = "1"
    return response


@app.exception_handler(Exception)
async def unexpected_error(request: Request, _: Exception) -> JSONResponse:
    """兜底异常只暴露请求编号，日志保持白名单元数据。"""
    request_id = _request_id(request)
    log_event(
        "request.unexpected_error",
        component="api",
        request_id=request_id,
        route_template=_route_template(request),
        outcome="failed",
        reason_code="UNEXPECTED_ERROR",
    )
    return _error_response(
        request,
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="服务暂时无法完成请求，请稍后重试。",
    )


def _require_auth_service() -> AuthenticationService:
    if auth_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="认证服务尚未配置。",
        )
    return auth_service


def _require_registration_service() -> RegistrationService:
    service = _require_auth_service()
    registration = RegistrationService(service.engine)
    if not registration.ready or not registration_schema_ready(service.engine):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="注册暂不可用，请联系管理员完成邮件配置和数据库升级。",
        )
    return registration


def _registration_http_error(error: RegistrationError) -> HTTPException:
    detail = str(error)
    if "频繁" in detail or "达上限" in detail:
        code = status.HTTP_429_TOO_MANY_REQUESTS
    elif "暂不可用" in detail or "邮件发送失败" in detail:
        code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif "被使用" in detail:
        code = status.HTTP_409_CONFLICT
    else:
        code = status.HTTP_400_BAD_REQUEST
    return HTTPException(status_code=code, detail=detail)


def _require_import_admission() -> tuple[object, object]:
    if import_admission is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="真实数据导入尚未配置。",
        )
    return import_admission


def _require_import_status_service() -> ImportStatusService:
    """状态页复用已通过 Pilot 配置门禁的受控数据库连接。"""
    service, _ = _require_import_admission()
    return ImportStatusService(service.engine)  # type: ignore[union-attr]


def _require_import_task_action_service() -> ImportTaskActionService:
    """人工动作复用同一 Pilot 导入服务与队列，不开放文件或自由任务投递。"""
    service, _ = _require_import_admission()
    return ImportTaskActionService(service.engine, service.dispatcher)  # type: ignore[union-attr]


def _require_import_metrics_service() -> ImportMetricsService:
    """指标只读取已通过 Pilot 门禁的任务数据库，不读取文件或 broker。"""
    service, _ = _require_import_admission()
    return ImportMetricsService(service.engine)  # type: ignore[union-attr]


def _require_knowledge_publisher() -> KnowledgeBasePublisher:
    if knowledge_publisher is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="知识库发布服务尚未配置。",
        )
    return knowledge_publisher


def _knowledge_document_inputs(documents) -> tuple[KnowledgeDocumentInput, ...]:
    """将受控 API Schema 映射到发布与去重共用的内部资料输入。"""
    return tuple(
        KnowledgeDocumentInput(
            source_name=document.source_name,
            document_kind=document.document_kind,
            text=document.text,
            authorization_scope_ref=document.authorization_scope_ref,
            content_blocks=tuple(
                KnowledgeContentBlock(
                    kind=block.kind,
                    text=block.text,
                    title=block.title,
                    asset_ref=block.asset_ref,
                )
                for block in document.content_blocks
            ),
        )
        for document in documents
    )


def _knowledge_publish_error_detail(error: KnowledgeStoreError) -> str:
    """避免向页面回显内部校验码、指纹或既有资料元数据。"""
    if str(error) == "KNOWLEDGE_DOCUMENT_CONTENT_DUPLICATED":
        return "检测到重复资料：上传文件或内容已经存在，未进行切分或写入。"
    if str(error) == "KNOWLEDGE_BASE_CHANGED":
        return "知识库已更新，请刷新当前资料后重新发布。"
    if str(error) == "KNOWLEDGE_DOCUMENT_REFERENCE_UNAVAILABLE":
        return "保留资料已失效或不可复用，请刷新当前资料。"
    if str(error) == "KNOWLEDGE_DOCUMENT_SOURCE_DUPLICATED":
        return "资料名称重复，替换资料前请取消保留同名旧资料。"
    return "资料或版本信息不符合发布规则。"


@app.get(
    "/api/v1/auth/registration/status",
    response_model=RegistrationStatusResponse,
    summary="读取公开注册状态",
)
# 原邮箱注册状态判断：
# def registration_status(response: Response) -> RegistrationStatusResponse:
#     settings = registration_settings()
#     available = bool(
#         auth_service is not None
#         and settings.ready
#         and registration_schema_ready(auth_service.engine)
#     )
#     issue_csrf_cookie(response)
#     return RegistrationStatusResponse(
#         available=available,
#         terms_version=TERMS_VERSION,
#         message=""
#         if available
#         else "邮箱验证码注册暂未开放，请联系管理员配置邮件服务并升级数据库。",
#         login_available=auth_service is not None,
#         mock_experience_available=auth_service is None and mock_system is not None,
#         shared_workspace=True,
#     )
def registration_status(response: Response) -> RegistrationStatusResponse:
    settings = registration_settings()
    available = bool(
        auth_service is not None
        and settings.enabled
        and account_registration_schema_ready(auth_service.engine)
    )
    issue_csrf_cookie(response)
    return RegistrationStatusResponse(
        available=available,
        terms_version=TERMS_VERSION,
        message="" if available else "账号注册暂未开放，请联系管理员。",
        login_available=auth_service is not None,
        mock_experience_available=auth_service is None and mock_system is not None,
        shared_workspace=True,
        registration_mode="account_password",
    )


@app.post(
    "/api/v1/auth/registration/code",
    response_model=RegistrationCodeResponse,
    summary="发送注册邮箱验证码",
)
def send_registration_code(
    payload: RegistrationCodeRequest,
    request: Request,
) -> RegistrationCodeResponse:
    require_csrf(request)
    client_key = request.client.host if request.client else "unknown"
    try:
        result = _require_registration_service().send_code(payload.email, client_key)
    except RegistrationError as error:
        raise _registration_http_error(error) from None
    return RegistrationCodeResponse(
        message="如果此邮箱可以注册，验证码已发送；已注册账号请返回密码登录。",
        retry_after_seconds=result.retry_after_seconds,
    )


@app.post(
    "/api/v1/auth/registration",
    response_model=AuthSessionResponse,
    summary="注册并登录工作区账号",
)
def register_account(
    payload: RegistrationRequest,
    request: Request,
    response: Response,
) -> AuthSessionResponse:
    require_csrf(request)
    service = _require_auth_service()
    try:
        session = _require_registration_service().register(
            login_name=payload.login_name,
            email=payload.email,
            password=payload.password,
            password_confirmation=payload.password_confirmation,
            code=payload.code,
            terms_accepted=payload.terms_accepted,
            terms_version=payload.terms_version,
            session_ttl=service.session_ttl,
        )
    except RegistrationError as error:
        raise _registration_http_error(error) from None
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session.token,
        httponly=True,
        samesite="strict",
        secure=https_enabled(),
        max_age=int(service.session_ttl.total_seconds()),
        path="/",
    )
    issue_csrf_cookie(response)
    return _auth_identity_response(session.user_id)


def _auth_identity_response(user_id):
    identity = _require_auth_service().account_identity(user_id)
    return AuthSessionResponse(user_id=user_id, **identity)


@app.post(
    "/api/v1/auth/accounts",
    response_model=AuthSessionResponse,
    status_code=201,
    summary="账号密码注册并登录普通用户",
)
def register_password_account(
    payload: AccountRegistrationRequest, request: Request, response: Response
):
    require_csrf(request)
    service = _require_auth_service()
    if not account_registration_schema_ready(service.engine):
        raise HTTPException(503, "账号数据库尚未准备好。")
    try:
        session = RegistrationService(service.engine).register_account(
            **payload.model_dump(),
            client_key=request.client.host if request.client else "unknown",
            session_ttl=service.session_ttl,
        )
    except RegistrationError as error:
        raise _registration_http_error(error) from None
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session.token,
        httponly=True,
        samesite="strict",
        secure=https_enabled(),
        max_age=int(service.session_ttl.total_seconds()),
        path="/",
    )
    issue_csrf_cookie(response)
    return _auth_identity_response(session.user_id)


@app.post("/api/v1/auth/login", response_model=AuthSessionResponse, summary="账号密码登录")
def login(payload: LoginRequest, response: Response) -> AuthSessionResponse:
    try:
        session = _require_auth_service().login(payload.login_name, payload.password)
    except AuthenticationError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录失败。") from None
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session.token,
        httponly=True,
        samesite="strict",
        secure=https_enabled(),
        max_age=int((_require_auth_service().session_ttl).total_seconds()),
        path="/",
    )
    issue_csrf_cookie(response)
    return _auth_identity_response(session.user_id)


@app.post("/api/v1/auth/logout", status_code=status.HTTP_204_NO_CONTENT, summary="退出登录")
def logout(request: Request, response: Response) -> Response:
    require_csrf(request)
    service = _require_auth_service()
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        service.logout(token)
    office_documents.discard_owner(_response_cache_scope(request))
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    response.delete_cookie("qa_core_csrf", path="/")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@app.get("/api/v1/auth/me", response_model=AuthSessionResponse, summary="当前登录状态")
def current_user(request: Request) -> AuthSessionResponse:
    # 手动体验服务只在 dev/test 的公开合成 Mock 下运行，刻意不连接 Pilot
    # 认证库。向页面返回固定的本地体验身份，避免前端把未配置的认证服务
    # 误当成需要输入真实管理员账号；该身份不授予任何 Pilot 数据访问权限。
    if auth_service is None and mock_system is not None:
        mock_login_required = (
            os.getenv("QA_CORE_MOCK_LOGIN_REQUIRED", "false").strip().lower() == "true"
        )
        return AuthSessionResponse(
            user_id=MOCK_EXPERIENCE_USER_ID,
            role="admin",
            login_name="mock.local",
            status="mock_login_required" if mock_login_required else "authenticated",
        )
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="需要登录。")
    try:
        user_id = _require_auth_service().authenticated_user(token)
    except AuthenticationError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="需要登录。") from None
    return _auth_identity_response(user_id)


def _authenticated_profile_user_id(request: Request) -> str:
    """个人中心始终只读取当前会话本人，不能通过参数指定其他账号。"""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="需要登录。")
    try:
        return _require_auth_service().authenticated_user(token)
    except AuthenticationError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="需要登录。") from None


def _account_profile_response(user_id: str) -> AccountProfileResponse:
    profile = _require_auth_service().account_profile(user_id)
    return AccountProfileResponse(**profile.__dict__)


@app.get("/api/v1/auth/profile", response_model=AccountProfileResponse, summary="当前个人中心资料")
def account_profile(request: Request) -> AccountProfileResponse:
    """只返回当前会话账号的受控资料和界面偏好。"""
    if auth_service is None and mock_system is not None:
        return AccountProfileResponse(
            user_id=MOCK_EXPERIENCE_USER_ID,
            login_name="mock.local",
            account_state="active",
            identity_state="mock_local_experience",
            role="admin",
            preference_persistence="mock_ephemeral",
        )
    return _account_profile_response(_authenticated_profile_user_id(request))


@app.get("/api/v1/auth/history", summary="读取本人数据库问答历史")
def personal_history(request: Request):
    return AccountHistory(_require_auth_service().engine).load(
        _authenticated_profile_user_id(request)
    )


@app.put("/api/v1/auth/history", summary="保存本人数据库问答历史")
def save_personal_history(payload: PersonalHistoryUpdateRequest, request: Request):
    require_csrf(request)
    user = _authenticated_profile_user_id(request)
    try:
        return AccountHistory(_require_auth_service().engine).save(
            user, payload.workspace, payload.revision
        )
    except HistoryConflict as error:
        raise HTTPException(409, str(error)) from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@app.get("/api/v1/admin/accounts", summary="管理员读取账号目录，不返回密码或邮箱")
def admin_accounts(request: Request):
    if getattr(request.state, "role", None) != "admin":
        raise HTTPException(403, "需要管理员权限。")
    return list_accounts(_require_auth_service().engine)


@app.patch("/api/v1/admin/accounts/{user_id}", summary="管理员调整角色或停用账号")
def admin_account_access(user_id: UUID, payload: AccountAccessUpdateRequest, request: Request):
    require_csrf(request)
    if getattr(request.state, "role", None) != "admin":
        raise HTTPException(403, "需要管理员权限。")
    try:
        update_account(
            _require_auth_service().engine,
            request.state.user_id,
            str(user_id),
            payload.role,
            payload.account_state,
        )
    except PermissionError as error:
        raise HTTPException(403, str(error)) from None
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
    except LookupError as error:
        raise HTTPException(404, str(error)) from None
    return {"updated": True}


@app.put(
    "/api/v1/auth/profile/preferences",
    response_model=AccountProfileResponse,
    summary="更新个人中心偏好",
)
def update_account_preferences(
    payload: AccountPreferenceUpdateRequest, request: Request
) -> AccountProfileResponse:
    """保存当前账号的语言/主题偏好；联系方式和身份绑定另走受控流程。"""
    require_csrf(request)
    user_id = _authenticated_profile_user_id(request)
    profile = _require_auth_service().update_account_preferences(
        user_id,
        language=payload.language,
        theme=payload.theme,
    )
    return AccountProfileResponse(**profile.__dict__)


def _feedback_actor(request: Request) -> str:
    """反馈链仅使用认证身份；公开合成体验使用明确标记的本地身份。"""
    if auth_service is None:
        if (
            mock_system is not None
            or os.getenv("QA_CORE_TESTING", "false").strip().lower() == "true"
        ):
            return MOCK_EXPERIENCE_USER_ID
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="反馈服务需要管理员认证或本地公开合成 Mock。",
        )
    user_id = getattr(request.state, "user_id", None)
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="需要登录。")
    return user_id


def _feedback_response(record: FeedbackRecord) -> FeedbackResponse:
    return FeedbackResponse(**record.__dict__, persistence=feedback_store.persistence)


def _feedback_error(error: FeedbackStoreError) -> HTTPException:
    code = str(error)
    if code in {
        "FEEDBACK_NOT_FOUND",
        "FEEDBACK_AGENT_RUN_NOT_FOUND",
        "FEEDBACK_EXECUTION_NOT_FOUND",
    }:
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="反馈关联记录不存在。")
    if code == "FEEDBACK_OPTIMISTIC_CONFLICT":
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="反馈已被其他管理员更新，请刷新后重试。"
        )
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="反馈字段未通过受控校验。"
    )


def _operational_observability_error(error: OperationalObservabilityError) -> HTTPException:
    code = str(error)
    if code in {"OBSERVABILITY_ALERT_NOT_FOUND", "OBSERVABILITY_IMPROVEMENT_NOT_FOUND"}:
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="受控运行记录不存在。")
    if code == "OBSERVABILITY_OPTIMISTIC_CONFLICT":
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="记录已被其他管理员更新，请刷新后重试。",
        )
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="运行治理字段未通过受控校验。",
    )


def _operational_alert_response(alert: OperationalAlert) -> OperationalAlertResponse:
    return OperationalAlertResponse(**alert.__dict__)


def _improvement_candidate_response(
    candidate: ImprovementCandidate,
) -> ImprovementCandidateResponse:
    return ImprovementCandidateResponse(**candidate.__dict__)


@app.post(
    "/api/v1/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
    summary="提交受控反馈分类",
)
def submit_feedback(payload: FeedbackSubmitRequest, request: Request) -> FeedbackResponse:
    """只记录分类与安全引用，反馈正文不会进入数据库或运行轨迹。"""
    if auth_service is not None:
        require_csrf(request)
    try:
        record = feedback_store.submit(
            session_id=payload.session_id,
            feedback_kind=payload.feedback_kind,
            category=payload.category,
            created_by_username=_feedback_actor(request),
            agent_run_id=payload.agent_run_id,
            execution_id=payload.execution_id,
        )
    except FeedbackStoreError as error:
        raise _feedback_error(error) from error
    operational_observability_store.record_feedback(
        feedback_id=record.feedback_id,
        feedback_kind=record.feedback_kind,
        category=record.category,
    )
    return _feedback_response(record)


@app.get(
    "/api/v1/admin/feedback",
    response_model=list[FeedbackResponse],
    summary="查看反馈处理队列",
)
def list_feedback(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
) -> list[FeedbackResponse]:
    _feedback_actor(request)
    try:
        return [
            _feedback_response(item)
            for item in feedback_store.list(status=status_filter, limit=limit)
        ]
    except FeedbackStoreError as error:
        raise _feedback_error(error) from error


@app.patch(
    "/api/v1/admin/feedback/{feedback_id}",
    response_model=FeedbackResponse,
    summary="更新反馈处理状态",
)
def update_feedback(
    feedback_id: str,
    payload: FeedbackStatusUpdateRequest,
    request: Request,
) -> FeedbackResponse:
    if auth_service is not None:
        require_csrf(request)
    try:
        record = feedback_store.update_status(
            feedback_id=feedback_id,
            status=payload.status,
            actor_username=_feedback_actor(request),
            expected_row_version=payload.expected_row_version,
            resolution_code=payload.resolution_code,
        )
    except FeedbackStoreError as error:
        raise _feedback_error(error) from error
    return _feedback_response(record)


@app.get("/api/v1/admin/observability/cache", summary="查看缓存保护状态与聚合计数")
def get_cache_observability(request: Request) -> dict:
    _feedback_actor(request)
    knowledge = assistant.authorized_rag
    return {
        "query_response": query_response_cache.snapshot(),
        "knowledge": knowledge.cache_snapshot()
        if callable(getattr(knowledge, "cache_snapshot", None))
        else None,
    }


@app.get(
    "/api/v1/admin/observability/trends",
    response_model=list[OperationalTrendPointResponse],
    summary="查看 Agent、工作流或 Tool 的安全时间序列",
)
def operational_trends(
    request: Request,
    dimension_type: str = Query(..., pattern="^(agent|workflow|tool|release|system)$"),
    dimension_key: str = Query(..., min_length=1, max_length=64),
    hours: int = Query(default=24, ge=1, le=720),
) -> list[OperationalTrendPointResponse]:
    _feedback_actor(request)
    try:
        points = operational_observability_store.trend(
            dimension_type=dimension_type,
            dimension_key=dimension_key,
            hours=hours,
        )
    except OperationalObservabilityError as error:
        raise _operational_observability_error(error) from error
    return [OperationalTrendPointResponse(**point.__dict__) for point in points]


@app.post(
    "/api/v1/admin/observability/alerts/evaluate",
    response_model=list[OperationalAlertResponse],
    summary="基于持久安全计数评估错误预算告警",
)
def evaluate_operational_alerts(
    request: Request,
    hours: int = Query(default=24, ge=1, le=720),
) -> list[OperationalAlertResponse]:
    if auth_service is not None:
        require_csrf(request)
    _feedback_actor(request)
    try:
        alerts = operational_observability_store.evaluate_error_budget(hours=hours)
    except OperationalObservabilityError as error:
        raise _operational_observability_error(error) from error
    return [_operational_alert_response(alert) for alert in alerts]


@app.get(
    "/api/v1/admin/observability/alerts",
    response_model=list[OperationalAlertResponse],
    summary="查看去重后的运行告警与恢复状态",
)
def list_operational_alerts(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=100),
) -> list[OperationalAlertResponse]:
    _feedback_actor(request)
    try:
        alerts = operational_observability_store.list_alerts(status=status_filter, limit=limit)
    except OperationalObservabilityError as error:
        raise _operational_observability_error(error) from error
    return [_operational_alert_response(alert) for alert in alerts]


@app.patch(
    "/api/v1/admin/observability/alerts/{alert_id}",
    response_model=OperationalAlertResponse,
    summary="人工确认已看到的安全告警",
)
def acknowledge_operational_alert(
    alert_id: str,
    payload: OperationalAlertAcknowledgeRequest,
    request: Request,
) -> OperationalAlertResponse:
    if auth_service is not None:
        require_csrf(request)
    try:
        alert = operational_observability_store.acknowledge_alert(
            alert_id=alert_id,
            actor_username=_feedback_actor(request),
            expected_row_version=payload.expected_row_version,
        )
    except OperationalObservabilityError as error:
        raise _operational_observability_error(error) from error
    return _operational_alert_response(alert)


@app.get(
    "/api/v1/admin/observability/improvements",
    response_model=list[ImprovementCandidateResponse],
    summary="查看反馈和发布健康形成的评测改进候选",
)
def list_improvement_candidates(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=100),
) -> list[ImprovementCandidateResponse]:
    _feedback_actor(request)
    try:
        candidates = operational_observability_store.list_improvements(
            status=status_filter, limit=limit
        )
    except OperationalObservabilityError as error:
        raise _operational_observability_error(error) from error
    return [_improvement_candidate_response(candidate) for candidate in candidates]


@app.patch(
    "/api/v1/admin/observability/improvements/{candidate_id}",
    response_model=ImprovementCandidateResponse,
    summary="人工审批评测候选或确认其已进入当前评测基线",
)
def transition_improvement_candidate(
    candidate_id: str,
    payload: ImprovementCandidateActionRequest,
    request: Request,
) -> ImprovementCandidateResponse:
    if auth_service is not None:
        require_csrf(request)
    baseline_ref = None
    if payload.action == "include_in_baseline":
        _, baseline_ref = load_evaluation_snapshot()
    try:
        candidate = operational_observability_store.transition_improvement(
            candidate_id=candidate_id,
            action=payload.action,
            actor_username=_feedback_actor(request),
            expected_row_version=payload.expected_row_version,
            baseline_ref=baseline_ref,
        )
    except OperationalObservabilityError as error:
        raise _operational_observability_error(error) from error
    return _improvement_candidate_response(candidate)


@app.post(
    "/api/v1/imports",
    response_model=ImportAdmissionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="接收真实数据导入批次",
)
async def admit_import(
    request: Request,
    files: list[UploadFile] = File(...),
    entity_kinds: list[str] = Form(...),
    source_system: str = Form(..., min_length=1, max_length=64),
    source_export_id: str = Form(..., min_length=1, max_length=128),
    schema_version: str = Form(..., min_length=1, max_length=64),
    authorization_scope_ref: str = Form(..., min_length=1, max_length=128),
    batch_type: str = Form("HISTORICAL_FULL", max_length=32),
    business_date_start: date | None = Form(None),
    business_date_end: date | None = Form(None),
    complete_snapshot: bool = Form(True),
    catalog_preview_id: str | None = Form(None),
) -> ImportAdmissionResponse:
    """先持久化待处理任务，再向受控队列投递其内部 ID。"""
    require_csrf(request)
    if len(files) != len(entity_kinds):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="文件类型参数不匹配。"
        )
    if source_system.startswith("external__"):
        raise HTTPException(
            status_code=403, detail="外部来源由同步接口维护，不能通过手工上传覆盖。"
        )
    service, storage = _require_import_admission()
    staged_files = []
    try:
        for uploaded_file, entity_kind in zip(files, entity_kinds, strict=True):
            staged_files.append(await storage.stage(uploaded_file, entity_kind=entity_kind))
        result = service.admit(
            submitted_by_user_id=request.state.user_id,
            submission=ImportSubmission(
                source_system=source_system,
                source_export_id=source_export_id,
                schema_version=schema_version,
                authorization_scope_ref=authorization_scope_ref,
                batch_type=batch_type,
                business_date_start=business_date_start,
                business_date_end=business_date_end,
                complete_snapshot=complete_snapshot,
                catalog_preview_id=catalog_preview_id,
            ),
            staged_files=staged_files,
            correlation_id=_correlation_id(request),
        )
        if result.reused:
            storage.remove(staged_files)
    except CatalogError as error:
        storage.remove(staged_files)
        raise HTTPException(status_code=error.status, detail=str(error)) from error
    except ImportAdmissionError as error:
        storage.remove(staged_files)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="导入文件或信息不符合要求。"
        ) from error
    except Exception:
        storage.remove(staged_files)
        raise
    return ImportAdmissionResponse(**result.__dict__)


@app.post(
    "/api/v1/imports/preview",
    response_model=ImportPreviewResponse,
    summary="预检导入字段映射，不落盘",
)
async def preview_import(
    request: Request,
    files: list[UploadFile] = File(...),
    entity_kinds: list[str] = Form(...),
    schema_version: str = Form(..., min_length=1, max_length=64),
    source_system: str = Form(DEFAULT_CATALOG_SOURCE, min_length=1, max_length=64),
) -> ImportPreviewResponse:
    """只读取受限 CSV 片段，绝不创建批次、保存文件或返回原始行。"""
    require_csrf(request)
    if schema_version == PRODUCT_CATALOG_SCHEMA:
        if source_system.startswith("external__"):
            raise HTTPException(
                status_code=403, detail="外部来源由同步接口维护，手工上传请选择工作区来源。"
            )
        if len(files) != 1 or entity_kinds != ["PRODUCT_MASTER"]:
            raise HTTPException(status_code=400, detail="请选择一份商品主表 CSV。")
        if not (files[0].filename or "").lower().endswith(".csv"):
            raise HTTPException(status_code=400, detail="商品主表仅支持 UTF-8 CSV。")
        try:
            payload = await files[0].read(MAX_CATALOG_BYTES + 1)
            return ImportPreviewResponse(
                **_require_catalog().preview(payload, source_system, request.state.user_id)
            )
        except CatalogError as error:
            raise HTTPException(status_code=error.status, detail=str(error)) from error
    try:
        result = await preview_import_files(
            files=files, entity_kinds=entity_kinds, schema_version=schema_version
        )
    except ImportPreviewError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="导入预检无法完成；请使用当前 UTF-8 CSV 模板并核对文件类型。",
        ) from error
    return ImportPreviewResponse(
        valid=result.valid,
        dry_run=result.dry_run,
        file_results=[item.__dict__ for item in result.file_results],
        quality_checks=list(result.quality_checks),
        publish_checkpoint=result.publish_checkpoint,
    )


@app.get(
    "/api/v1/imports/capabilities",
    response_model=ImportCapabilityCatalogResponse,
    summary="查看受控手动上传与连接器预留目录",
)
def get_import_capabilities() -> ImportCapabilityCatalogResponse:
    """仅返回本地静态目录；不探测、授权或连接任何第三方系统。"""
    return ImportCapabilityCatalogResponse(**import_capabilities())


# 原外部接口将领域错误直接交给通用 HTTP 处理器，503 提示会被隐藏：
# except CatalogError as error:
#     raise HTTPException(status_code=error.status, detail=str(error)) from error
# 新接口仅返回服务内部定义的可公开领域错误；未知异常仍由通用处理器隐藏。
def _external_connections():
    service, storage = _require_import_admission()
    return ExternalConnections(service, storage)


def _external_error(request: Request, error: CatalogError) -> JSONResponse:
    return _error_response(request, status_code=error.status, detail=str(error))


@app.get("/api/v1/external/capabilities", summary="外部接口接入目录")
def external_capabilities():
    return ExternalConnections.capabilities()


@app.get("/api/v1/external/connections", summary="当前账号的外部连接状态")
def external_connection_list(request: Request):
    try:
        return _external_connections().list(request.state.user_id)
    except CatalogError as error:
        return _external_error(request, error)


@app.post("/api/v1/external/connections", status_code=201, summary="保存外部 API 连接配置")
def external_connection_create(request: Request, payload: ImportConnectorDraftCreateRequest):
    require_csrf(request)
    try:
        return _external_connections().create(payload.model_dump(), request.state.user_id)
    except CatalogError as error:
        return _external_error(request, error)
    except ImportConnectorDraftError as error:
        raise HTTPException(status_code=400, detail="连接配置未通过校验。") from error


@app.post("/api/v1/external/connections/{connection_id}/test", summary="验证只读连接，不更新商品")
def external_connection_test(connection_id: UUID, request: Request):
    require_csrf(request)
    try:
        return _external_connections().test(str(connection_id), request.state.user_id)
    except CatalogError as error:
        return _external_error(request, error)


@app.post(
    "/api/v1/external/connections/{connection_id}/sync",
    status_code=202,
    summary="同步外部商品，经校验后发布",
)
async def external_connection_sync(connection_id: UUID, request: Request):
    require_csrf(request)
    try:
        return await _external_connections().sync(str(connection_id), request.state.user_id)
    except CatalogError as error:
        return _external_error(request, error)


@app.put(
    "/api/v1/external/connections/{connection_id}/demo-version", summary="切换公开合成演示资料版本"
)
def external_connection_version(connection_id: UUID, request: Request, version: str = Query(...)):
    require_csrf(request)
    try:
        return _external_connections().set_demo_version(
            str(connection_id), request.state.user_id, version
        )
    except CatalogError as error:
        return _external_error(request, error)


@app.get("/api/v1/external/connections/{connection_id}/history", summary="同步记录与已发布批次")
def external_connection_history(connection_id: UUID, request: Request):
    try:
        return _external_connections().history(str(connection_id), request.state.user_id)
    except CatalogError as error:
        return _external_error(request, error)


@app.get(
    "/api/v1/imports/connector-drafts",
    response_model=list[ImportConnectorDraftSummaryResponse],
    summary="查看当前管理员保存的外部连接草稿",
)
def list_import_connector_drafts(
    request: Request, limit: int = Query(default=20, ge=1, le=50)
) -> list[ImportConnectorDraftSummaryResponse]:
    """只返回非敏感摘要；不回显资源标识、授权登记或任何凭据。"""
    service, _ = _require_import_admission()
    drafts = ImportConnectorDraftService(service.engine).list_for_user(  # type: ignore[union-attr]
        user_id=request.state.user_id,
        limit=limit,
    )
    return [ImportConnectorDraftSummaryResponse(**draft.__dict__) for draft in drafts]


@app.post(
    "/api/v1/imports/connector-drafts",
    response_model=ImportConnectorDraftSummaryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="保存外部数据源的非敏感连接草稿",
)
def create_import_connector_draft(
    request: Request, payload: ImportConnectorDraftCreateRequest
) -> ImportConnectorDraftSummaryResponse:
    """保存选项与登记引用；不接收凭据、不发起连通性测试或第三方调用。"""
    require_csrf(request)
    service, _ = _require_import_admission()
    try:
        draft = ImportConnectorDraftService(service.engine).create(  # type: ignore[union-attr]
            user_id=request.state.user_id,
            draft=ImportConnectorDraftInput(**payload.model_dump()),
        )
    except ImportConnectorDraftError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="连接草稿不符合当前目录或安全要求；请核对选项且不要填写凭据。",
        ) from error
    return ImportConnectorDraftSummaryResponse(**draft.__dict__)


@app.post("/api/v1/knowledge-bases/file-preview", summary="本地解析办公知识资料")
async def preview_knowledge_document(request: Request, file: UploadFile = File(...)) -> dict:
    from starlette.concurrency import run_in_threadpool

    from app.knowledge_file_parser import MAX_BYTES, KnowledgeFileError, preview_knowledge_file

    require_csrf(request)
    _feedback_actor(request)
    try:
        data = await file.read(MAX_BYTES + 1)
        return await run_in_threadpool(preview_knowledge_file, file.filename or "", data)
    except KnowledgeFileError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    finally:
        await file.close()


@app.post(
    "/api/v1/knowledge-bases/duplicates",
    response_model=KnowledgeDuplicateCheckResponse,
    summary="发布前检查授权资料是否重复",
)
def check_knowledge_duplicates(
    request: Request, payload: KnowledgeDuplicateCheckRequest
) -> KnowledgeDuplicateCheckResponse:
    """仅比较受控内容的 MD5，不创建文档、切块、向量或知识库版本。"""
    require_csrf(request)
    try:
        duplicate_source_names = (
            _require_knowledge_publisher().find_duplicate_document_source_names(
                documents=_knowledge_document_inputs(payload.documents)
            )
        )
    except KnowledgeStoreError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="资料内容未通过去重检查。",
        ) from error
    return KnowledgeDuplicateCheckResponse(duplicate_source_names=list(duplicate_source_names))


@app.post(
    "/api/v1/knowledge-bases",
    response_model=KnowledgeBasePublishResponse,
    status_code=status.HTTP_201_CREATED,
    summary="发布授权知识库版本",
)
def publish_knowledge_base(
    request: Request, payload: KnowledgeBasePublishRequest
) -> KnowledgeBasePublishResponse:
    """仅登录管理员可将已登记授权的资料发布为一个新的知识库版本。"""
    require_csrf(request)
    try:
        publication = _require_knowledge_publisher().publish(
            version_key=payload.version_key,
            documents=_knowledge_document_inputs(payload.documents),
            base_version_id=payload.base_version_id,
            retained_document_version_ids=tuple(payload.retained_document_version_ids),
            chunking_config=ChunkingConfig(
                parent_chunk_size=payload.chunking_config.parent_chunk_size,
                child_chunk_size=payload.chunking_config.child_chunk_size,
                child_chunk_overlap=payload.chunking_config.child_chunk_overlap,
            ),
        )
    except KnowledgeStoreError as error:
        raise HTTPException(
            status_code=409 if str(error) == "KNOWLEDGE_BASE_CHANGED" else 400,
            detail=_knowledge_publish_error_detail(error),
        ) from error
    # 发布器已在数据库提交后失效所有相关缓存；回传清理状态便于运维重试。
    return KnowledgeBasePublishResponse(
        knowledge_base_version_id=publication.knowledge_base_version_id,
        version_key=publication.version_key,
        document_count=publication.document_count,
        cache_cleanup_state=publication.cache_cleanup_state,
        chunking_config={
            "parent_chunk_size": publication.chunking_config.parent_chunk_size,
            "child_chunk_size": publication.chunking_config.child_chunk_size,
            "child_chunk_overlap": publication.chunking_config.child_chunk_overlap,
        },
    )


@app.get(
    "/api/v1/knowledge-bases",
    response_model=list[KnowledgeBaseVersionSummaryResponse],
    summary="查看授权知识库版本",
)
def list_knowledge_bases(
    request: Request,
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=100_000),
    query: str = Query(default="", max_length=128),
    current_only: bool = Query(default=False),
) -> list[KnowledgeBaseVersionSummaryResponse]:
    """仅返回版本与资料登记摘要，不返回正文、内容指纹或检索文本。"""
    versions = _require_knowledge_publisher().list_versions(
        limit=limit, offset=offset, query=query, current_only=current_only
    )
    return [
        KnowledgeBaseVersionSummaryResponse(
            knowledge_base_version_id=version.knowledge_base_version_id,
            version_key=version.version_key,
            visibility_state=version.visibility_state,
            published_at=version.published_at,
            retired_at=version.retired_at,
            chunking_config={
                "parent_chunk_size": version.chunking_config.parent_chunk_size,
                "child_chunk_size": version.chunking_config.child_chunk_size,
                "child_chunk_overlap": version.chunking_config.child_chunk_overlap,
            },
            documents=[
                {
                    "source_name": document.source_name,
                    "document_kind": document.document_kind,
                    "authorization_scope_ref": document.authorization_scope_ref,
                    "document_version_id": document.document_version_id,
                    "reusable": document.reusable,
                }
                for document in version.documents
            ],
        )
        for version in versions
    ]


@app.post("/api/v1/knowledge-bases/cache-cleanup", summary="重试知识缓存维护")
def retry_knowledge_cache_cleanup(request: Request) -> dict:
    require_csrf(request)
    _feedback_actor(request)
    try:
        _require_knowledge_publisher().retry_cache_cleanup()
    except Exception as error:
        raise HTTPException(
            status_code=503, detail="缓存维护失败，请稍后重试。", headers={"Retry-After": "1"}
        ) from error
    return {"cache_cleanup_state": "completed"}


@app.get(
    "/api/v1/imports/tasks",
    response_model=list[ImportTaskStatusResponse],
    summary="查看当前管理员的导入任务状态",
)
def list_import_tasks(
    request: Request,
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=100_000),
    state_filter: str = Query(
        default="", alias="state", pattern="^(|all|active|failed|cancelled|completed)$"
    ),
    query: str = Query(default="", max_length=128),
) -> list[ImportTaskStatusResponse]:
    """仅展示当前管理员创建的任务，不返回文件或业务数据。"""
    statuses = _require_import_status_service().list_for_user(
        request.state.user_id, limit=limit, offset=offset, state_filter=state_filter, query=query
    )
    return [
        ImportTaskStatusResponse(
            target_module=task_status.target_module,
            task_id=task_status.task_id,
            batch_id=task_status.batch_id,
            state=task_status.state,
            state_label=task_status.state_label,
            attempt_no=task_status.attempt_no,
            created_at=task_status.created_at,
            state_changed_at=task_status.state_changed_at,
            finished_at=task_status.finished_at,
            completed_step_count=task_status.completed_step_count,
            total_step_count=task_status.total_step_count,
            latest_completed_step=(
                ImportCompletedStepResponse(**task_status.latest_completed_step.__dict__)
                if task_status.latest_completed_step is not None
                else None
            ),
            completed_steps=[
                ImportCompletedStepResponse(**step.__dict__) for step in task_status.completed_steps
            ],
            failed_step=task_status.failed_step,
            failure_message=task_status.failure_message,
            recommended_action=task_status.recommended_action,
            can_retry=task_status.can_retry,
            can_cancel=task_status.can_cancel,
        )
        for task_status in statuses
    ]


def _import_task_action_error(error: ImportTaskActionError) -> HTTPException:
    code = str(error)
    if code == "IMPORT_TASK_NOT_FOUND":
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="导入任务不存在。")
    if code in {"IMPORT_TASK_STATE_CHANGED", "IMPORT_RETRY_ALREADY_ACTIVE"}:
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="任务状态已变化，请刷新后重试。"
        )
    if code == "IMPORT_RETRY_LIMIT_REACHED":
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="该任务已达到受控重试上限。"
        )
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="当前任务不支持此操作。"
    )


@app.post(
    "/api/v1/imports/tasks/{task_id}/retry",
    response_model=ImportTaskActionResponse,
    summary="人工重试失败导入",
)
def retry_import_task(task_id: str, request: Request) -> ImportTaskActionResponse:
    require_csrf(request)
    try:
        result = _require_import_task_action_service().retry_failed(
            task_id=task_id, user_id=request.state.user_id
        )
    except ImportTaskActionError as error:
        raise _import_task_action_error(error) from error
    return ImportTaskActionResponse(**result.__dict__)


@app.post(
    "/api/v1/imports/tasks/{task_id}/cancel",
    response_model=ImportTaskActionResponse,
    summary="取消尚未开始的导入",
)
def cancel_import_task(task_id: str, request: Request) -> ImportTaskActionResponse:
    require_csrf(request)
    try:
        result = _require_import_task_action_service().cancel_pending(
            task_id=task_id, user_id=request.state.user_id
        )
    except ImportTaskActionError as error:
        raise _import_task_action_error(error) from error
    return ImportTaskActionResponse(**result.__dict__)


@app.get("/", include_in_schema=False)
def web_home() -> FileResponse:
    """提供同源 Web 入口；业务权限由认证与接口策略控制。"""
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/health", response_model=HealthResponse, summary="健康检查（兼容入口）")
@app.get("/api/v1/health", response_model=HealthResponse, summary="健康检查")
def health() -> HealthResponse:
    configured, rag_status = bailian_rag_status()
    return HealthResponse(
        status="ok",
        service="nes-ai-qa-core",
        version="1.4.0",
        llm_required=False,
        cloud_rag_configured=configured,
        cloud_rag_status=rag_status,
    )


@app.get("/api/v1/health/live", response_model=LivenessResponse, summary="进程存活检查")
async def health_live() -> LivenessResponse:
    """在事件循环中返回，不受同步业务处理线程池排队影响。"""
    return liveness()


@app.get("/ready", response_model=ReadinessResponse, summary="依赖就绪检查（兼容入口）")
@app.get("/api/v1/health/ready", response_model=ReadinessResponse, summary="当前范围依赖就绪检查")
def health_ready(response: Response) -> ReadinessResponse:
    result = readiness()
    response.status_code = 200 if result.status == "ready" else 503
    return result


@app.get(
    "/api/v1/system/metrics/api",
    response_model=ApiMetricsSnapshotResponse,
    summary="查看本进程 API 指标聚合快照",
)
def api_metrics_snapshot() -> dict[str, object]:
    """仅返回固定低基数聚合；当前请求将在响应完成后计入下一次快照。"""
    return api_request_metrics.snapshot()


@app.get(
    "/api/v1/system/metrics/imports",
    response_model=ImportMetricsSnapshotResponse,
    summary="查看导入任务运行指标聚合快照",
)
def import_metrics_snapshot() -> dict[str, object]:
    """只聚合任务状态；pending 是数据库队列深度代理，不是 Redis broker 深度。"""
    return _require_import_metrics_service().snapshot().as_response()


@app.get(
    "/api/v1/system/metrics/ai",
    response_model=AiMetricsSnapshotResponse,
    summary="查看 RAG、模型和现有缓存的聚合指标",
)
def ai_metrics_snapshot() -> dict[str, object]:
    """仅返回进程内受控聚合；Token 只统计模型明确回传的 usage。"""
    return ai_runtime_metrics.snapshot()


@app.get("/api/v1/system/status", response_model=SystemStatusResponse, summary="当前数据与降级状态")
def system_status() -> SystemStatusResponse:
    """返回页面所需的真实系统边界，绝不把公开示例标记为业务数据批次。"""
    if tool_mock_system is not None:
        return SystemStatusResponse(
            data_date=tool_mock_system.data_coverage,
            data_batch=tool_mock_system.retail_metrics.data_version_key,
            data_mode=(
                "pilot_mock_public_synthetic"
                if pilot_mock_tools is not None
                else "mock_public_synthetic"
            ),
            degraded=False,
            degradation_reason=(
                "当前 Pilot 使用仓库内公开合成 Mock 工具数据；保留管理员认证与"
                "PostgreSQL 运行审计，不读取 Pilot 业务数据，也不向 Mock 写入任何数据。"
                if pilot_mock_tools is not None
                else "当前使用仓库内公开合成 Mock 系统；不读取 Pilot 业务数据，"
                "也不向 Mock 写入任何数据。"
            ),
        )
    if structured_metrics is not None:
        return _pilot_system_status()
    return SystemStatusResponse(
        data_date=None,
        data_batch=None,
        data_mode="public_synthetic_demo",
        degraded=True,
        degradation_reason=(
            "当前为公开合成演示：未接入真实业务数据、正式数据库或导入批次；"
            "问答仅使用仓库内公开示例与本地检索。"
        ),
    )


@app.get(
    "/api/v1/agents/platform",
    response_model=MultiAgentPlatformStatusResponse,
    summary="查看本地多 Agent 平台状态",
)
def multi_agent_platform_status() -> MultiAgentPlatformStatusResponse:
    """返回控制面与执行引擎真实状态，不把计划预览描述为工作流执行。"""
    status = multi_agent_control_plane.platform_status()
    status["workflow_execution_state"] = (
        "fixed_graph_ready" if multi_agent_engine is not None else "disabled"
    )
    status["active_runtime"] = getattr(agent_runtime, "runtime_name", "qa_core")
    status["active_runtime_ref"] = getattr(agent_runtime, "runtime_ref", "qa-core-native-v1")
    status["run_recording_state"] = _run_recording_state()
    status["definition_store_state"] = (
        "postgresql_persisted" if multi_agent_definition_store is not None else "registry_only"
    )
    return MultiAgentPlatformStatusResponse(**status)


def _run_recording_state() -> str:
    """返回记录能力的真实持久化语义，供 Studio 避免把 Mock 当作审计库。"""
    if multi_agent_run_recorder is None:
        return "disabled"
    if multi_agent_run_recorder.__class__.__name__.startswith("InMemory"):
        return "mock_ephemeral"
    return "postgresql_persisted"


@app.get(
    "/api/v1/agents",
    response_model=list[AgentDefinitionResponse],
    summary="查看已登记 Agent",
)
def list_agent_definitions() -> list[AgentDefinitionResponse]:
    return [_agent_definition_response(agent) for agent in multi_agent_control_plane.list_agents()]


def _agent_lifecycle_or_503() -> AgentLifecycleService:
    if agent_lifecycle_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent 生命周期存储尚未配置（需要 PostgreSQL）。",
        )
    return agent_lifecycle_service


@app.get(
    "/api/v1/agents/{agent_key}/versions",
    response_model=list[AgentDefinitionResponse],
    summary="查看 Agent 的受控版本历史",
)
def list_agent_versions(agent_key: str) -> list[AgentDefinitionResponse]:
    service = _agent_lifecycle_or_503()
    return [_agent_definition_response(item) for item in service.list_versions(agent_key=agent_key)]


@app.post(
    "/api/v1/agents/{agent_key}/drafts",
    response_model=AgentDefinitionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="从既有 Agent 创建只读元数据草稿",
)
def create_agent_metadata_draft(
    agent_key: str,
    request: Request,
    payload: AgentDraftCreateRequest,
) -> AgentDefinitionResponse:
    """页面不能编辑 Skill、Tool、角色、模型策略或任何写入/委派权限。"""
    require_csrf(request)
    try:
        agent = _agent_lifecycle_or_503().create_metadata_draft(
            agent_key=agent_key,
            source_version=payload.source_version,
            version=payload.version,
            display_name=payload.display_name,
            description=payload.description,
        )
    except (AgentLifecycleError, MultiAgentStoreError) as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent 草稿未通过受控版本或静态校验。",
        ) from error
    return _agent_definition_response(agent)


@app.post(
    "/api/v1/agents/{agent_key}/validate",
    response_model=AgentValidationResponse,
    summary="静态校验待创建 Agent 草稿",
)
def validate_agent_metadata_draft(
    agent_key: str,
    request: Request,
    payload: AgentDraftCreateRequest,
) -> AgentValidationResponse:
    require_csrf(request)
    store = _definition_store_or_503()
    source = store.get_agent_version(agent_key=agent_key, version=payload.source_version)
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="来源 Agent 版本不存在。")
    candidate = AgentDefinition(
        agent_key=source.agent_key,
        display_name=payload.display_name.strip(),
        description=payload.description.strip(),
        role=source.role,
        version=payload.version,
        state=DefinitionState.DRAFT,
        domain=source.domain,
        tool_names=source.tool_names,
        skill_names=source.skill_names,
        model_policy=source.model_policy,
        can_delegate=source.can_delegate,
        can_write=source.can_write,
    )
    try:
        store.validate_agent_draft(candidate)
    except MultiAgentStoreError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Agent 草稿未通过静态校验。",
        ) from error
    return AgentValidationResponse(
        agent_key=agent_key,
        version=payload.version,
        valid=True,
        checks=[
            "version_format",
            "skill_binding_immutable",
            "tool_permission_immutable",
            "read_only_policy",
        ],
    )


@app.post(
    "/api/v1/agents/{agent_key}/release-baseline",
    response_model=ReleaseCandidateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="登记 Agent 的已发布稳定回滚基线",
)
def bootstrap_agent_release_baseline(
    agent_key: str,
    payload: AgentLifecycleBaselineRequest,
    request: Request,
) -> ReleaseCandidateResponse:
    require_csrf(request)
    agent = _definition_store_or_503().get_agent_version(
        agent_key=agent_key, version=payload.agent_version
    )
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent 版本不存在。")
    if agent.row_version != payload.expected_agent_row_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Agent 版本已变化，请刷新后重试。"
        )
    try:
        _, baseline_ref = load_evaluation_snapshot()
        candidate = _agent_lifecycle_or_503().bootstrap_baseline(
            agent=agent,
            baseline_ref=baseline_ref,
            actor=_release_actor(request),
            baseline_summary={"agent_lifecycle": True, "agent_key": agent_key},
        )
    except (AgentLifecycleError, ReleaseGovernanceError, ReleaseGateEvaluationError) as error:
        if isinstance(error, ReleaseGovernanceError):
            raise _release_error(error) from error
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Agent 稳定基线不可登记。"
        ) from error
    return _release_candidate_response(candidate)


@app.post(
    "/api/v1/agents/{agent_key}/release-candidates",
    response_model=ReleaseCandidateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="从 Agent 草稿创建带生效时间的 G1-G7 候选",
)
def create_agent_release_candidate(
    agent_key: str,
    payload: AgentLifecycleCandidateCreateRequest,
    request: Request,
) -> ReleaseCandidateResponse:
    require_csrf(request)
    agent = _definition_store_or_503().get_agent_version(
        agent_key=agent_key, version=payload.agent_version
    )
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent 草稿不存在。")
    if agent.row_version != payload.expected_agent_row_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Agent 草稿已变化，请刷新后重试。"
        )
    try:
        _, baseline_ref = load_evaluation_snapshot()
        candidate = _agent_lifecycle_or_503().create_candidate(
            agent=agent,
            baseline_ref=baseline_ref,
            effective_from=payload.effective_from,
        )
    except (
        AgentLifecycleError,
        MultiAgentStoreError,
        ReleaseGovernanceError,
        ReleaseGateEvaluationError,
    ) as error:
        if isinstance(error, ReleaseGovernanceError):
            raise _release_error(error) from error
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Agent 候选未通过静态或生效时间校验。"
        ) from error
    return _release_candidate_response(candidate)


@app.post(
    "/api/v1/workflows/{workflow_key}/publish",
    summary="已停用的旧工作流直接发布入口",
)
def publish_workflow_definition(
    workflow_key: str,
    request: Request,
    payload: WorkflowPublishRequest | None = None,
) -> None:
    """保留路由以明确拒绝旧客户端，绝不再绕过 G1-G7。"""
    require_csrf(request)
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="直接发布已停用；请创建发布候选并依次通过评测、安全、批准和灰度门禁。",
    )


def _release_store_or_503() -> ReleaseGovernanceStore:
    if release_governance_store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="发布治理存储尚未配置（需要 PostgreSQL）。",
        )
    return release_governance_store


def _release_candidate_response(candidate: ReleaseCandidate) -> ReleaseCandidateResponse:
    return ReleaseCandidateResponse(**candidate.__dict__)


def _release_detail_response(candidate: ReleaseCandidate) -> ReleaseCandidateDetailResponse:
    events = _release_store_or_503().list_events(release_id=candidate.release_id)
    return ReleaseCandidateDetailResponse(
        **candidate.__dict__,
        events=[
            ReleaseEventResponse(
                event_id=event.event_id,
                event_type=event.event_type,
                reason_code=event.reason_code,
                metadata=event.metadata,
                created_at=event.created_at,
            )
            for event in events
        ],
    )


def _release_error(error: ReleaseGovernanceError) -> HTTPException:
    code = str(error)
    if code == "RELEASE_BOOTSTRAP_ALREADY_INITIALIZED":
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="稳定基线已经登记，无需重复操作。请为草稿创建发布候选。",
        )
    if code in {"RELEASE_CANDIDATE_NOT_FOUND", "RELEASE_WORKFLOW_NOT_FOUND"}:
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="发布候选或工作流版本不存在。"
        )
    if code in {
        "RELEASE_CANDIDATE_INVALID",
        "RELEASE_SUMMARY_INVALID",
        "RELEASE_APPROVER_INVALID",
    }:
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="发布候选字段未通过受控校验。"
        )
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail="发布治理状态或版本已变化，请刷新后重试。"
    )


def _assert_release_review_inputs_current(candidate: ReleaseCandidate) -> None:
    """批准、灰度或提升前重新核对评测和运行合同，拒绝复用过期结论。"""
    try:
        _, evaluation_ref = load_evaluation_snapshot()
    except ReleaseGateEvaluationError as error:
        raise ReleaseGovernanceError("RELEASE_EVALUATION_BASELINE_MISSING") from error
    current_ref = release_gate_evaluator.reviewed_contract_ref(evaluation_ref=evaluation_ref)
    if candidate.reviewed_contract_ref != current_ref or candidate.baseline_ref != evaluation_ref:
        raise ReleaseGovernanceError("RELEASE_REVIEW_INPUT_CHANGED")


def _reload_control_plane_from_store() -> None:
    """治理推广/回滚成功后才装载新的 registered 定义。"""
    global multi_agent_control_plane, release_workflow_selector
    definition_store = _definition_store_or_503()
    multi_agent_control_plane = definition_store.control_plane()
    release_store = _release_store_or_503()
    release_workflow_selector = ReleaseWorkflowSelector(
        release_store=release_store,
        definition_store=definition_store,
        reviewed_contract_ref_provider=lambda: release_gate_evaluator.reviewed_contract_ref(),
    )
    _reload_engines()


def _release_actor(request: Request) -> str:
    """复用受认证管理员身份；公开合成测试只能使用明确的本地身份。"""
    return _feedback_actor(request)


@app.post(
    "/api/v1/workflows/{workflow_key}/release-baseline",
    response_model=ReleaseCandidateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="显式登记已有稳定工作流为发布治理基线",
)
def bootstrap_workflow_release_baseline(
    workflow_key: str,
    payload: ReleaseBaselineRequest,
    request: Request,
) -> ReleaseCandidateResponse:
    """仅接纳已 registered 的历史版本，给后续灰度提供可回滚目标。"""
    require_csrf(request)
    definition_store = _definition_store_or_503()
    release_store = _release_store_or_503()
    workflow = definition_store.get_workflow_version(
        workflow_key=workflow_key,
        version=payload.workflow_version,
    )
    if workflow is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="工作流版本不存在。")
    if workflow.state is not DefinitionState.REGISTERED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="只有既有已发布版本可登记为稳定基线。"
        )
    if workflow.row_version != payload.expected_workflow_row_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="工作流版本已变化，请刷新后重试。"
        )
    try:
        baseline, baseline_ref = load_evaluation_snapshot()
        candidate = release_store.bootstrap_stable_release(
            workflow_key=workflow_key,
            workflow_version=workflow.version,
            workflow_row_version=workflow.row_version or 1,
            baseline_ref=baseline_ref,
            reviewed_contract_ref=release_gate_evaluator.reviewed_contract_ref(
                evaluation_ref=baseline_ref
            ),
            baseline_summary=baseline_quality_summary(baseline, baseline_ref),
            acknowledged_by_username=_release_actor(request),
        )
    except ReleaseGateEvaluationError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="缺少可复现的公开合成评测基线。"
        ) from error
    except ReleaseGovernanceError as error:
        raise _release_error(error) from error
    return _release_candidate_response(candidate)


@app.post(
    "/api/v1/workflows/{workflow_key}/release-candidates",
    response_model=ReleaseCandidateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="从已保存草稿创建受控发布候选",
)
def create_workflow_release_candidate(
    workflow_key: str,
    payload: ReleaseCandidateCreateRequest,
    request: Request,
) -> ReleaseCandidateResponse:
    """静态校验先行；客户端不能提交任何伪造的门禁通过结论。"""
    require_csrf(request)
    definition_store = _definition_store_or_503()
    release_store = _release_store_or_503()
    workflow = definition_store.get_workflow_version(
        workflow_key=workflow_key,
        version=payload.workflow_version,
    )
    if workflow is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="工作流草稿不存在。")
    if workflow.state is not DefinitionState.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="发布候选只能引用当前草稿版本。"
        )
    if workflow.row_version != payload.expected_workflow_row_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="工作流草稿已变化，请刷新后重试。"
        )
    try:
        definition_store.validate_workflow_draft(workflow)
        _, baseline_ref = load_evaluation_snapshot()
        active = next(
            (
                item
                for item in release_store.list_candidates(workflow_key=workflow_key)
                if item.state == "active"
            ),
            None,
        )
        if active is None:
            raise ReleaseGovernanceError("RELEASE_STABLE_BASELINE_MISSING")
        candidate = release_store.create_candidate(
            workflow_key=workflow_key,
            workflow_version=workflow.version,
            workflow_row_version=workflow.row_version or 1,
            baseline_ref=baseline_ref,
            reviewed_contract_ref=release_gate_evaluator.reviewed_contract_ref(
                evaluation_ref=baseline_ref
            ),
        )
    except ReleaseGateEvaluationError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="缺少可复现的公开合成评测基线。"
        ) from error
    except (MultiAgentStoreError, ReleaseGovernanceError) as error:
        if isinstance(error, ReleaseGovernanceError):
            raise _release_error(error) from error
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="工作流静态校验未通过。"
        ) from error
    return _release_candidate_response(candidate)


@app.post(
    "/api/v1/releases/{release_id}/evaluate",
    response_model=ReleaseCandidateDetailResponse,
    summary="按顺序执行 G1 至 G4 自动门禁",
)
def evaluate_release_candidate(
    release_id: str,
    payload: ReleaseActionRequest,
    request: Request,
) -> ReleaseCandidateDetailResponse:
    require_csrf(request)
    release_store = _release_store_or_503()
    try:
        candidate = release_store.get_candidate(release_id)
        _assert_release_review_inputs_current(candidate)
        if candidate.row_version != payload.expected_row_version:
            raise ReleaseGovernanceError("RELEASE_OPTIMISTIC_CONFLICT")
        stable_summary: dict[str, object] | None = None
        if candidate.stable_release_id:
            stable_summary = release_store.get_candidate(candidate.stable_release_id).gate_summary
        for gate, passed, summary in release_gate_evaluator.evaluate(stable_summary=stable_summary):
            candidate = release_store.record_gate(
                release_id=candidate.release_id,
                gate=gate,
                passed=passed,
                summary=summary,
                expected_row_version=candidate.row_version,
            )
            if not passed:
                break
    except ReleaseGateEvaluationError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="公开合成评测基线不可用。"
        ) from error
    except ReleaseGovernanceError as error:
        raise _release_error(error) from error
    return _release_detail_response(candidate)


@app.post(
    "/api/v1/releases/{release_id}/approval-request",
    response_model=ReleaseCandidateDetailResponse,
    summary="在 G1-G4 通过后提交人工批准请求",
)
def request_release_approval(
    release_id: str,
    payload: ReleaseActionRequest,
    request: Request,
) -> ReleaseCandidateDetailResponse:
    require_csrf(request)
    try:
        release_store = _release_store_or_503()
        current = release_store.get_candidate(release_id)
        _assert_release_review_inputs_current(current)
        candidate = release_store.request_approval(
            release_id=release_id,
            expected_row_version=payload.expected_row_version,
        )
    except ReleaseGovernanceError as error:
        raise _release_error(error) from error
    return _release_detail_response(candidate)


@app.post(
    "/api/v1/releases/{release_id}/approve",
    response_model=ReleaseCandidateDetailResponse,
    summary="由当前管理员批准发布候选",
)
def approve_release_candidate(
    release_id: str,
    payload: ReleaseActionRequest,
    request: Request,
) -> ReleaseCandidateDetailResponse:
    require_csrf(request)
    try:
        release_store = _release_store_or_503()
        current = release_store.get_candidate(release_id)
        _assert_release_review_inputs_current(current)
        candidate = release_store.approve(
            release_id=release_id,
            username=_release_actor(request),
            expected_row_version=payload.expected_row_version,
        )
    except ReleaseGovernanceError as error:
        raise _release_error(error) from error
    return _release_detail_response(candidate)


@app.post(
    "/api/v1/releases/{release_id}/rollout",
    response_model=ReleaseCandidateDetailResponse,
    summary="按 10/25/50/100 阶梯推进会话稳定灰度",
)
def set_release_rollout(
    release_id: str,
    payload: ReleaseRolloutRequest,
    request: Request,
) -> ReleaseCandidateDetailResponse:
    require_csrf(request)
    try:
        release_store = _release_store_or_503()
        current = release_store.get_candidate(release_id)
        _assert_release_review_inputs_current(current)
        candidate = release_store.set_rollout(
            release_id=release_id,
            percent=payload.percent,
            expected_row_version=payload.expected_row_version,
        )
    except ReleaseGovernanceError as error:
        raise _release_error(error) from error
    return _release_detail_response(candidate)


@app.post(
    "/api/v1/releases/{release_id}/promote",
    response_model=ReleaseCandidateDetailResponse,
    summary="将已完成 100% 灰度的候选原子推广为稳定版本",
)
def promote_release_candidate(
    release_id: str,
    payload: ReleaseActionRequest,
    request: Request,
) -> ReleaseCandidateDetailResponse:
    require_csrf(request)
    try:
        release_store = _release_store_or_503()
        current = release_store.get_candidate(release_id)
        _assert_release_review_inputs_current(current)
        candidate = release_store.activate_candidate(
            release_id=release_id,
            expected_row_version=payload.expected_row_version,
        )
        _reload_control_plane_from_store()
    except ReleaseGovernanceError as error:
        raise _release_error(error) from error
    return _release_detail_response(candidate)


@app.post(
    "/api/v1/releases/{release_id}/health",
    response_model=ReleaseCandidateDetailResponse,
    summary="记录安全健康信号；连续三次失败自动回滚",
)
def record_release_health(
    release_id: str,
    payload: ReleaseHealthRequest,
    request: Request,
) -> ReleaseCandidateDetailResponse:
    require_csrf(request)
    try:
        candidate = _release_store_or_503().record_health(
            release_id=release_id,
            healthy=payload.healthy,
            reason_code=payload.reason_code,
        )
        operational_observability_store.record_release_health(
            release_id=release_id,
            healthy=payload.healthy,
        )
        if candidate.state == "rolled_back":
            _reload_control_plane_from_store()
    except ReleaseGovernanceError as error:
        raise _release_error(error) from error
    return _release_detail_response(candidate)


@app.post(
    "/api/v1/releases/{release_id}/rollback",
    response_model=ReleaseCandidateDetailResponse,
    summary="由管理员显式回滚已批准或灰度候选",
)
def rollback_release_candidate(
    release_id: str,
    payload: ReleaseActionRequest,
    request: Request,
    reason_code: str = Query(default="MANUAL_ROLLBACK", pattern=r"^[A-Z][A-Z0-9_]{2,80}$"),
) -> ReleaseCandidateDetailResponse:
    require_csrf(request)
    try:
        candidate = _release_store_or_503().rollback(
            release_id=release_id,
            reason_code=reason_code,
            expected_row_version=payload.expected_row_version,
        )
        _reload_control_plane_from_store()
    except ReleaseGovernanceError as error:
        raise _release_error(error) from error
    return _release_detail_response(candidate)


@app.get(
    "/api/v1/releases",
    response_model=list[ReleaseCandidateResponse],
    summary="查看安全发布候选摘要",
)
def list_release_candidates(
    workflow_key: str | None = Query(default=None, pattern=r"^[a-z][a-z0-9-]{1,63}$"),
) -> list[ReleaseCandidateResponse]:
    return [
        _release_candidate_response(candidate)
        for candidate in _release_store_or_503().list_candidates(workflow_key=workflow_key)
    ]


@app.get(
    "/api/v1/releases/{release_id}",
    response_model=ReleaseCandidateDetailResponse,
    summary="查看发布候选与门禁事件",
)
def get_release_candidate(release_id: str) -> ReleaseCandidateDetailResponse:
    try:
        candidate = _release_store_or_503().get_candidate(release_id)
    except ReleaseGovernanceError as error:
        raise _release_error(error) from error
    return _release_detail_response(candidate)


@app.get(
    "/api/v1/workflows/{workflow_key}/versions",
    response_model=list[WorkflowDefinitionResponse],
    summary="查看工作流版本历史",
)
def list_workflow_versions(workflow_key: str) -> list[WorkflowDefinitionResponse]:
    store = _definition_store_or_503()
    return [
        _workflow_definition_response(item)
        for item in store.list_workflow_versions(workflow_key=workflow_key)
    ]


@app.post(
    "/api/v1/workflows/{workflow_key}/drafts",
    response_model=WorkflowDefinitionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="从历史版本创建受控元数据草稿",
)
def create_workflow_metadata_draft(
    workflow_key: str,
    request: Request,
    payload: WorkflowDraftCreateRequest,
) -> WorkflowDefinitionResponse:
    """在线维护仅改名称/说明；执行图与权限由来源版本继承。"""
    require_csrf(request)
    store = _definition_store_or_503()
    try:
        workflow = store.create_metadata_draft(
            workflow_key=workflow_key,
            source_version=payload.source_version,
            version=payload.version,
            display_name=payload.display_name,
            description=payload.description,
        )
    except MultiAgentStoreError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="工作流草稿未通过受控校验。"
        ) from error
    return _workflow_definition_response(workflow)


@app.post(
    "/api/v1/workflows/{workflow_key}/validate",
    response_model=WorkflowValidationResponse,
    summary="校验已保存的工作流版本",
)
def validate_workflow_version(
    workflow_key: str,
    request: Request,
    payload: WorkflowDraftCreateRequest,
) -> WorkflowValidationResponse:
    """只进行注册表/依赖图静态校验；不执行工具、模型或业务查询。"""
    require_csrf(request)
    store = _definition_store_or_503()
    try:
        source_versions = store.list_workflow_versions(workflow_key=workflow_key)
        source = next(
            (item for item in source_versions if item.version == payload.source_version), None
        )
        if source is None:
            raise MultiAgentStoreError("WORKFLOW_VERSION_NOT_FOUND")
        candidate = WorkflowDefinition(
            workflow_key=source.workflow_key,
            display_name=payload.display_name.strip(),
            description=payload.description.strip(),
            version=payload.version,
            state=DefinitionState.DRAFT,
            route_intents=source.route_intents,
            steps=source.steps,
            execution_mode=source.execution_mode,
            domain=source.domain,
        )
        store.validate_workflow_draft(candidate)
    except MultiAgentStoreError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="工作流草稿未通过受控校验。"
        ) from error
    return WorkflowValidationResponse(
        workflow_key=workflow_key,
        version=payload.version,
        valid=True,
        checks=["version_format", "agent_allowlist", "dependency_graph", "timeout_bounds"],
    )


@app.get(
    "/api/v1/workflows/{workflow_key}/diff",
    response_model=WorkflowDiffResponse,
    summary="比较两个工作流版本的受控定义字段",
)
def diff_workflow_versions(
    workflow_key: str,
    from_version: str = Query(pattern=r"^v[1-9][0-9]*$"),
    to_version: str = Query(pattern=r"^v[1-9][0-9]*$"),
) -> WorkflowDiffResponse:
    store = _definition_store_or_503()
    versions = {
        item.version: item for item in store.list_workflow_versions(workflow_key=workflow_key)
    }
    before = versions.get(from_version)
    after = versions.get(to_version)
    if before is None or after is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="指定工作流版本不存在。")
    changed_fields = [
        name
        for name in (
            "display_name",
            "description",
            "route_intents",
            "steps",
            "execution_mode",
            "domain",
        )
        if getattr(before, name) != getattr(after, name)
    ]
    return WorkflowDiffResponse(
        workflow_key=workflow_key,
        from_version=from_version,
        to_version=to_version,
        changed_fields=changed_fields,
        execution_graph_changed=bool(
            {"route_intents", "steps", "execution_mode", "domain"} & set(changed_fields)
        ),
    )


def _definition_store_or_503() -> MultiAgentDefinitionStore:
    if multi_agent_definition_store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="工作流定义存储尚未配置（需要 PostgreSQL）。",
        )
    return multi_agent_definition_store


@app.get(
    "/api/v1/agents/eval-baseline",
    response_model=AgentEvalBaselineResponse,
    summary="查看最近一次合成评测基线",
)
def agent_eval_baseline() -> AgentEvalBaselineResponse:
    """只返回聚合基线；评测结果文件不存在时明确 404，不伪造指标。"""
    from app.agent_eval import load_baseline

    baseline = load_baseline()
    if baseline is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="评测基线尚未生成；请先运行 scripts/run_agent_eval.py。",
        )
    return AgentEvalBaselineResponse(**baseline)


@app.get(
    "/api/v1/agent-runs",
    response_model=list[AgentRunSummaryResponse],
    summary="查看最近的多 Agent 运行记录摘要",
)
def list_agent_runs(limit: int = Query(default=20, ge=1, le=50)) -> list[AgentRunSummaryResponse]:
    """只返回白名单运行元数据；运行记录服务未启用时明确 503。"""
    if multi_agent_run_recorder is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="多 Agent 运行记录服务尚未配置。",
        )
    runs = multi_agent_run_recorder.list_runs(limit=limit)
    return [
        AgentRunSummaryResponse(
            run_id=run.run_id,
            workflow_key=run.workflow_key,
            workflow_version=run.workflow_version,
            route_intent=run.route_intent,
            execution_mode=run.execution_mode,
            answer_mode=run.answer_mode,
            reason_code=run.reason_code,
            run_state=run.run_state,
            total_elapsed_ms=run.total_elapsed_ms,
            model_called=run.model_called,
            created_at=run.created_at,
            parent_run_id=run.parent_run_id,
            idempotency_ref=run.idempotency_ref,
            release_ref=run.release_ref,
            execution_agent_key=run.execution_agent_key,
            policy_ref=run.policy_ref,
            skill_revisions=list(run.skill_revisions),
            tool_elapsed_ms=run.tool_elapsed_ms,
            retry_count=run.retry_count,
            model_latency_ms=run.model_latency_ms,
            token_status=run.token_status,
            cost_status=run.cost_status,
            degraded_path=run.degraded_path,
        )
        for run in runs
    ]


@app.get(
    "/api/v1/agent-runs/{run_id}",
    response_model=AgentRunDetailResponse,
    summary="查看单次运行及步骤轨迹",
)
def get_agent_run(run_id: str) -> AgentRunDetailResponse:
    if multi_agent_run_recorder is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="多 Agent 运行记录服务尚未配置。",
        )
    run = multi_agent_run_recorder.load_run(run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="运行记录不存在。")
    return AgentRunDetailResponse(
        run_id=run.run_id,
        workflow_key=run.workflow_key,
        workflow_version=run.workflow_version,
        route_intent=run.route_intent,
        execution_mode=run.execution_mode,
        answer_mode=run.answer_mode,
        reason_code=run.reason_code,
        run_state=run.run_state,
        total_elapsed_ms=run.total_elapsed_ms,
        model_called=run.model_called,
        created_at=run.created_at,
        parent_run_id=run.parent_run_id,
        idempotency_ref=run.idempotency_ref,
        release_ref=run.release_ref,
        execution_agent_key=run.execution_agent_key,
        policy_ref=run.policy_ref,
        skill_revisions=list(run.skill_revisions),
        tool_elapsed_ms=run.tool_elapsed_ms,
        retry_count=run.retry_count,
        model_latency_ms=run.model_latency_ms,
        token_status=run.token_status,
        cost_status=run.cost_status,
        degraded_path=run.degraded_path,
        steps=[
            {
                "step_key": step["step_key"],
                "agent_key": step["agent_key"],
                "step_state": step["step_state"],
                "elapsed_ms": step["elapsed_ms"],
                "reason_code": step["reason_code"],
                "tool_name": step["tool_name"],
                "retry_count": step["retry_count"],
            }
            for step in run.steps
        ],
    )


@app.get(
    "/api/v1/workflows",
    response_model=list[WorkflowDefinitionResponse],
    summary="查看已登记固定工作流",
)
def list_workflow_definitions() -> list[WorkflowDefinitionResponse]:
    return [
        _workflow_definition_response(workflow)
        for workflow in multi_agent_control_plane.list_workflows()
    ]


@app.post(
    "/api/v1/agent-plans/preview",
    response_model=AgentPlanPreviewResponse,
    summary="预览固定 Agent 执行计划",
)
def preview_agent_plan(payload: AgentPlanPreviewRequest) -> AgentPlanPreviewResponse:
    """仅根据既有规则返回计划元数据，不执行 Agent、工具或模型。"""
    preview = multi_agent_control_plane.preview(payload.question)
    return AgentPlanPreviewResponse(
        route_intent=preview.route_intent.value,
        reason_code=preview.reason_code,
        workflow_key=preview.workflow.workflow_key if preview.workflow is not None else None,
        workflow_version=preview.workflow.version if preview.workflow is not None else None,
        execution_mode=preview.execution_mode,
        steps=[_workflow_step_response(step) for step in preview.steps],
    )


@app.post(
    "/api/v1/write-operations/preview",
    response_model=WriteOperationPreviewResponse,
    summary="预览未来写操作安全检查点，不执行",
)
def preview_write_operation(
    request: Request, payload: WriteOperationPreviewRequest
) -> WriteOperationPreviewResponse:
    """返回不可执行的写操作准入合同。

    此入口不接受目标系统、业务对象或自由参数；它不能创建任务、调用 Connector
    或改变数据。实际写 Connector 需要新的明确范围确认和单独实现。
    """
    require_csrf(request)
    try:
        preview = preview_future_write_operation(
            operation_key=payload.operation_key,
            idempotency_key=payload.idempotency_key,
        )
    except WriteOperationContractError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="写操作预览字段无效。",
        ) from error
    return WriteOperationPreviewResponse(
        operation_key=preview.operation_key,
        idempotency_ref=preview.idempotency_ref,
        execution_allowed=preview.execution_allowed,
        reason_code=preview.reason_code,
        required_checkpoints=list(preview.required_checkpoints),
        compensation_contract_required=preview.compensation_contract_required,
        contract_version=preview.contract_version,
    )


def _agent_definition_response(agent: AgentDefinition) -> AgentDefinitionResponse:
    return AgentDefinitionResponse(
        agent_key=agent.agent_key,
        display_name=agent.display_name,
        description=agent.description,
        role=agent.role.value,
        version=agent.version,
        state=agent.state.value,
        row_version=agent.row_version,
        domain=agent.domain,
        tool_names=list(agent.tool_names),
        skill_names=list(agent.skill_names),
        skills=[
            AgentSkillResponse(
                name=detail.name,
                title=detail.title,
                description=detail.description,
                source_path=detail.source_path,
                revision=detail.revision,
            )
            for detail in skill_details_for(agent.agent_key)
        ],
        model_policy=agent.model_policy.value,
        can_delegate=agent.can_delegate,
        can_write=agent.can_write,
    )


def _workflow_definition_response(
    workflow: WorkflowDefinition,
) -> WorkflowDefinitionResponse:
    return WorkflowDefinitionResponse(
        workflow_key=workflow.workflow_key,
        display_name=workflow.display_name,
        description=workflow.description,
        version=workflow.version,
        state=workflow.state.value,
        domain=workflow.domain,
        row_version=workflow.row_version,
        route_intents=[intent.value for intent in workflow.route_intents],
        execution_mode=workflow.execution_mode,
        steps=[_workflow_step_response(step) for step in workflow.steps],
    )


def _workflow_step_response(step: WorkflowStepDefinition) -> WorkflowStepResponse:
    return WorkflowStepResponse(
        step_key=step.step_key,
        agent_key=step.agent_key,
        depends_on=list(step.depends_on),
        required=step.required,
        timeout_ms=step.timeout_ms,
        max_attempts=step.max_attempts,
    )


def _pilot_system_status() -> SystemStatusResponse:
    """只读已发布版本的安全元数据；不返回业务事实、来源系统或内部 ID。"""
    try:
        current = resolve_current_published_data_version(
            structured_metrics.engine,
            source_system=structured_metrics.source_system,
        )
    except Exception:
        return SystemStatusResponse(
            data_mode="pilot_status_unavailable",
            degraded=True,
            degradation_reason="Pilot 已配置结构化问答，但当前无法读取已发布数据版本状态；请检查本机服务依赖后重试。",
        )
    if current is None:
        return SystemStatusResponse(
            data_mode="pilot_no_published_data",
            degraded=True,
            degradation_reason="Pilot 尚未发布可供问答使用的数据版本；系统不会把候选、失败或历史版本作为当前业务数据。",
        )
    date_start = current.get("data_date_start")
    date_end = current.get("data_date_end")
    coverage = _format_published_data_coverage(date_start, date_end)
    return SystemStatusResponse(
        data_date=coverage,
        data_batch=str(current["version_key"]),
        data_mode="pilot_published_data",
        degraded=False,
        degradation_reason="当前使用已正式发布的数据版本；页面仅显示版本与日期范围，不展示业务明细。",
    )


def _format_published_data_coverage(date_start: object, date_end: object) -> str | None:
    """将版本日期范围格式化为展示文本，不推断缺失数据。"""
    if isinstance(date_start, date) and isinstance(date_end, date):
        return f"{date_start.isoformat()} 至 {date_end.isoformat()}"
    return None


@app.post(
    "/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="上传 TXT 文档（兼容入口）",
)
@app.post(
    "/api/v1/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="上传 TXT 文档",
)
async def upload_document(file: UploadFile = File(...)) -> DocumentResponse:
    try:
        content = await file.read(MAX_DOCUMENT_BYTES + 1)
        document = store.add(file.filename or "", content)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    # 旧式本地资料库没有不可变版本号；上传后主动清理短时结果，避免同进程旧回答。
    query_response_cache.clear()
    return DocumentResponse(**document.__dict__)


@app.get("/documents", response_model=list[DocumentResponse], summary="查看文档（兼容入口）")
@app.get("/api/v1/documents", response_model=list[DocumentResponse], summary="查看文档")
def list_documents() -> list[DocumentResponse]:
    return [DocumentResponse(**document.__dict__) for document in store.list()]


_CACHEABLE_READ_INTENTS = frozenset(
    {
        Intent.SYSTEM_INFO,
        Intent.STRUCTURED_METRIC,
        Intent.RAG_DOCUMENT,
        Intent.MIXED_ANALYSIS,
        Intent.PRODUCT_QUERY,
        Intent.INVENTORY_QUERY,
        Intent.PRODUCT_ANALYSIS,
        Intent.ORDER_QUERY,
        Intent.FINANCE_METRIC,
        Intent.EXPENSE_QUERY,
        Intent.CRM_METRIC,
        Intent.LEAD_QUERY,
        Intent.REFUND_QUERY,
        Intent.TREND_METRIC,
    }
)


def _run_chat_request(
    request: ChatRequest,
    *,
    cancellation: Event | None = None,
    idempotency_key: str | None = None,
    cache_scope: str = "local-unauthenticated",
) -> ChatResponse:
    """执行一次问答，并在严格条件满足时复用短时只读结果。"""
    cache_eligible = _is_response_cache_eligible(request)
    resolution = query_response_cache.get_or_compute(
        scope=cache_scope,
        runtime_ref=_response_cache_runtime_ref(),
        version_ref=_response_cache_version_ref(),
        question=request.question,
        enabled_for_request=cache_eligible,
        compute=lambda: _run_chat_request_uncached(
            request,
            cancellation=cancellation,
            idempotency_key=idempotency_key,
        ),
        cacheable=lambda response: cache_eligible and _is_response_cacheable(response, request),
    )
    if resolution.status in {"hit", "coalesced"}:
        # 命中不复用旧运行/反馈引用；仍为当前会话恢复最小实体与意图承接。
        response = _restore_cached_chat_context(resolution.value, request)
        ai_runtime_metrics.record_query_completed(degraded=False)
        ai_runtime_metrics.record_cache_access(cache_kind="query_response", hit=True)
    else:
        response = resolution.value
        if resolution.status == "miss":
            ai_runtime_metrics.record_cache_access(cache_kind="query_response", hit=False)
    return response.model_copy(update={"cache_status": resolution.status})


def _run_chat_request_uncached(
    request: ChatRequest,
    *,
    cancellation: Event | None = None,
    idempotency_key: str | None = None,
) -> ChatResponse:
    """执行一次真实运行时调用并生成稳定 API 合同。"""
    try:
        execution = agent_runtime.run(
            AgentRuntimeRequest(
                session_id=request.session_id,
                question=request.question,
                cancellation=cancellation,
                idempotency_key=idempotency_key,
            )
        )
        result = execution.result
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from error
    tool_names = tuple(result.tool_names or ((result.tool_name,) if result.tool_name else ()))
    # 所有运行时在 API 边界归并低风险会话状态，避免原生、Pi、固定图和
    # Supervisor 对同一轮的实体/意图承接产生不一致的行为。
    conversation_memory.record_execution_context(
        result.session_id,
        intent=result.decision.intent.value,
        resolved_question=result.resolved_question,
        tool_names=tool_names,
    )
    session_context = conversation_memory.context(result.session_id)
    return ChatResponse(
        answer=result.answer,
        sources=[
            SourceResponse(
                filename=source.source,
                position=source.position,
                text=source.text,
                score=source.score,
                document_version_id=source.document_version_id,
                child_chunk_id=source.child_chunk_id,
                parent_chunk_id=source.parent_chunk_id,
                context_parent_chunk_ids=list(source.context_parent_chunk_ids),
                content_kind=source.content_kind,
            )
            for source in result.sources
        ],
        tool_name=result.tool_name,
        tool_names=list(tool_names),
        tool_argument=result.tool_argument,
        session_id=result.session_id,
        intent=result.decision.intent.value,
        routing_reason=result.decision.reason,
        routing_reason_code=result.decision.reason_code,
        resolved_question=result.resolved_question,
        answer_mode=result.answer_mode,
        needs_human_confirmation=result.needs_human_confirmation,
        memory_facts=conversation_memory.facts(result.session_id),
        session_context=SessionContextResponse(
            active_intent=session_context.active_intent,
            entity_type=session_context.entity_type,
            entity_id=session_context.entity_id,
            tool_names=list(session_context.tool_names),
        ),
        retrieval_mode=result.retrieval_mode,
        rerank_applied=result.rerank_applied,
        degraded_reason=result.degraded_reason,
        metric_evidence=(
            MetricEvidenceResponse(
                metric=result.metric_evidence.metric,
                formula=result.metric_evidence.formula,
                business_dates=list(result.metric_evidence.business_dates),
                data_version_id=result.metric_evidence.data_version_id,
                data_version_key=result.metric_evidence.data_version_key,
                source_system=result.metric_evidence.source_system,
                status_filter=result.metric_evidence.status_filter,
                currency=result.metric_evidence.currency,
            )
            if result.metric_evidence is not None
            else None
        ),
        rag_evidence=(
            RagEvidenceResponse(
                knowledge_base_version_id=result.rag_evidence.knowledge_base_version_id,
                knowledge_base_version_key=result.rag_evidence.knowledge_base_version_key,
                retrieval_contract_version=result.rag_evidence.retrieval_contract_version,
                retrieval_mode=result.rag_evidence.retrieval_mode,
            )
            if result.rag_evidence is not None
            else None
        ),
        agent_runtime=execution.runtime_name,
        agent_runtime_ref=execution.runtime_ref,
        execution_id=result.execution_id,
        agent_run_id=result.agent_run_id,
    )


def _is_response_cache_eligible(request: ChatRequest) -> bool:
    """只允许独立、只读且不依赖上一轮实体消歧的问题进入响应缓存。"""
    normalized = request.question.strip()
    if len(normalized) < 3 or normalized.isdigit():
        return False
    try:
        resolved = conversation_memory.resolve(request.session_id, request.question)
    except ValueError:
        return False
    if resolved != normalized:
        return False
    return route_question(resolved).intent in _CACHEABLE_READ_INTENTS


def _is_response_cacheable(response: ChatResponse, request: ChatRequest) -> bool:
    """拒答、错误、人工确认和会话承接结果永远不进入共享短时缓存。"""
    return (
        response.intent in {intent.value for intent in _CACHEABLE_READ_INTENTS}
        and response.resolved_question == request.question.strip()
        and not response.needs_human_confirmation
        and response.degraded_reason is None
        and response.answer_mode
        not in {
            "evidence_unavailable",
            "clarify_required",
            "capability_guidance",
            "mixed_local_evidence_fallback",
            "pi_local_fallback",
        }
    )


def _response_cache_runtime_ref() -> str:
    """运行时/策略切换与结果缓存隔离；不含用户问题或业务正文。"""
    return ":".join(
        (
            str(getattr(agent_runtime, "runtime_name", "qa_core")),
            str(getattr(agent_runtime, "runtime_ref", "qa-core-native-v1")),
            os.getenv("QA_CORE_AGENT_RUNTIME", "qa_core").strip().lower() or "qa_core",
            "evidence-coverage-v1",
        )
    )


def _response_cache_version_ref() -> str:
    """将发布数据/授权资料版本编码到 HMAC 输入，数据发布无需依赖 TTL 失效。"""
    parts: list[str] = []
    if tool_mock_system is not None:
        metric_service = tool_mock_system.retail_metrics
        parts.append(f"mock:{metric_service.data_version_id}:{metric_service.data_version_key}")
    elif structured_metrics is not None:
        try:
            current = resolve_current_published_data_version(
                structured_metrics.engine,
                source_system=structured_metrics.source_system,
            )
        except Exception:
            parts.append("published-data:unavailable")
        else:
            if current is None:
                parts.append("published-data:none")
            else:
                parts.append(
                    f"published-data:{current['data_version_id']}:{current['version_key']}"
                )
    else:
        parts.append("structured-data:not-configured")
    for domain, attribute in (("finance", "finance_metrics"), ("crm", "crm_metrics")):
        service = getattr(domain_services, attribute, None) or getattr(assistant, attribute, None)
        if service is None:
            continue
        try:
            current = resolve_current_published_data_version(
                service.engine, source_system=service.source_system
            )
        except Exception:
            parts.append(f"{domain}-data:unavailable")
        else:
            parts.append(
                f"{domain}-data:{current['data_version_id']}:{current['version_key']}"
                if current
                else f"{domain}-data:none"
            )
    knowledge_services = {
        id(service): service
        for service in (authorized_rag, getattr(assistant, "authorized_rag", None))
        if service is not None
    }
    for service in knowledge_services.values():
        knowledge_base = getattr(service, "knowledge_base", None)
        if callable(getattr(service, "cache_revision", None)):
            parts.append("database-knowledge:" + str(service.cache_revision()))
        elif knowledge_base is not None:
            parts.append(
                "knowledge-base:"
                f"{knowledge_base.knowledge_base_version_id}:{knowledge_base.version_key}:"
                f"{knowledge_base.retrieval_contract_version}"
            )
    if not knowledge_services:
        # 数据库知识库发布走主动清理；旧式本地资料按摘要变化隔离。
        documents = store.list()
        parts.append(
            "local-documents:" + ",".join(f"{item.id}:{item.chunk_count}" for item in documents)
        )
    return "|".join(parts)


def _restore_cached_chat_context(cached: ChatResponse, request: ChatRequest) -> ChatResponse:
    """命中后只重建当前会话的安全上下文，不能把旧会话的运行引用带回页面。"""
    conversation_memory.record(request.session_id, request.question, cached.answer)
    tool_names = tuple(cached.tool_names or ([cached.tool_name] if cached.tool_name else []))
    conversation_memory.record_execution_context(
        request.session_id,
        intent=cached.intent,
        resolved_question=cached.resolved_question,
        tool_names=tool_names,
    )
    context = conversation_memory.context(request.session_id)
    return cached.model_copy(
        deep=True,
        update={
            "session_id": request.session_id,
            "memory_facts": conversation_memory.facts(request.session_id),
            "session_context": SessionContextResponse(
                active_intent=context.active_intent,
                entity_type=context.entity_type,
                entity_id=context.entity_id,
                tool_names=list(context.tool_names),
            ),
            "execution_id": None,
            "agent_run_id": None,
        },
    )


def _run_chat_with_document(
    request: ChatRequest, *, cache_scope: str, cancellation=None, idempotency_key=None
) -> ChatResponse:
    try:
        intent = office_intent(request.question, request.output_format)
        if intent.format is None:
            return _run_chat_request(
                request,
                cache_scope=cache_scope,
                cancellation=cancellation,
                idempotency_key=idempotency_key,
            )
        if intent.template:
            content = template_content(request.question, intent.template)
            response = ChatResponse(
                answer=content.answer,
                sources=[],
                session_id=request.session_id,
                answer_mode="office_template",
                intent="office_document",
            )
        elif intent.provided:
            content = provided_content(request.question)
            response = ChatResponse(
                answer=content.answer,
                sources=[],
                session_id=request.session_id,
                answer_mode="office_provided_table",
                intent="office_document",
            )
        elif intent.catalog and re.search(r"商品目录|商品清单|所有商品|全部商品", intent.query):
            products = commerce_store.list_products()
            table = OfficeTableResponse(
                title="商品目录",
                columns=["商品编号", "商品名称", "价格（元）", "商品状态"],
                rows=[[item.product_id, item.name, item.price, item.status] for item in products],
                total_rows=len(products),
            )
            content = OfficeContent(
                "商品目录",
                request.question,
                f"已整理 {len(products)} 个商品。",
                [table],
                [
                    {
                        "filename": commerce_store.catalog_source_label,
                        "text": "本次读取的商品目录快照；不表示实时库存。",
                    }
                ],
            )
            response = ChatResponse(
                answer=content.answer,
                sources=[],
                session_id=request.session_id,
                answer_mode="office_catalog",
                intent="office_document",
            )
        else:
            response = _run_chat_request(
                request.model_copy(update={"question": intent.query, "output_format": "text"}),
                cache_scope=cache_scope,
                cancellation=cancellation,
                idempotency_key=idempotency_key,
            )
            content = content_from_response(request.question, response)
        if cancellation is not None and cancellation.is_set():
            return response
        document = office_documents.create(cache_scope, content, intent.format)
        return response.model_copy(update={"document": document})
    except OfficeDocumentError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error


@app.post("/api/v1/chat/documents/{document_id}/download", summary="下载本轮办公文件快照")
def download_office_document(
    document_id: str, payload: OfficeDownloadRequest, request: Request
) -> Response:
    if auth_service is not None:
        require_csrf(request)
    try:
        data, filename, mime_type = office_documents.download(
            document_id, _response_cache_scope(request), payload.format
        )
    except OfficeDocumentError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    return Response(
        data,
        media_type=mime_type,
        headers={
            "Content-Disposition": f"attachment; filename=office-document.{payload.format}; filename*=UTF-8''{quote(filename)}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.post("/chat", response_model=ChatResponse, summary="电商问答（兼容入口）")
@app.post("/api/v1/chat", response_model=ChatResponse, summary="电商问答与只读工具路由")
def chat(request: ChatRequest, http_request: Request = None) -> ChatResponse:
    if auth_service is not None and http_request is not None:
        require_csrf(http_request)
    internal_request = request.model_copy(
        update={
            "session_id": _conversation_session_ref(request.session_id, http_request),
        }
    )
    response = _run_chat_with_document(
        internal_request, cache_scope=_response_cache_scope(http_request)
    )
    return response.model_copy(update={"session_id": request.session_id})


def _stream_event(name: str, payload: dict[str, object]) -> str:
    """SSE 帧仅写受控状态或既有 API 响应，禁止加入诊断正文。"""
    return (
        f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n"
    )


@app.post("/api/v1/chat/stream", summary="受控问答流式状态与最终结果")
async def chat_stream(
    request: ChatStreamRequest, http_request: Request = None
) -> StreamingResponse:
    """真实 SSE 传输：先确认接收，再返回最终受控答案或停止状态。

    不伪造逐字模型输出。固定图收到取消后停止 fan-in/重试；已经进入不可中断
    第三方 I/O 的调用只能自行收尾，其结果不会再写回本条浏览器流。
    """
    if auth_service is not None and http_request is not None:
        require_csrf(http_request)
    cancellation = Event()
    stream_key = (_response_cache_scope(http_request), request.client_turn_id)
    internal_session = _conversation_session_ref(request.session_id, http_request)
    internal_turn = _conversation_turn_ref(request.client_turn_id, http_request)
    with _active_chat_streams_lock:
        if stream_key in _active_chat_streams:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="该对话轮次正在处理中。"
            )
        _active_chat_streams[stream_key] = cancellation

    async def events():
        try:
            yield _stream_event(
                "accepted",
                {
                    "turn_id": request.client_turn_id,
                    "message": "已接收，正在识别意图并准备受控工具。",
                },
            )
            response = await asyncio.to_thread(
                _run_chat_with_document,
                ChatRequest(
                    question=request.question,
                    session_id=internal_session,
                    output_format=request.output_format,
                ),
                cancellation=cancellation,
                idempotency_key=internal_turn,
                cache_scope=_response_cache_scope(http_request),
            )
            if cancellation.is_set():
                yield _stream_event(
                    "cancelled",
                    {
                        "turn_id": request.client_turn_id,
                        "message": "本轮已停止；后续步骤和重试不会继续执行。",
                    },
                )
                return
            public_response = response.model_copy(update={"session_id": request.session_id})
            yield _stream_event("complete", public_response.model_dump(mode="json"))
        except CacheBusyError:
            yield _stream_event(
                "error", {"detail": "请求处理中，请稍后重试。", "retry_after_seconds": 1}
            )
        except HTTPException as error:
            yield _stream_event("error", {"detail": str(error.detail)})
        except Exception:
            yield _stream_event("error", {"detail": "问答服务暂时不可用，请稍后重试。"})
        finally:
            with _active_chat_streams_lock:
                if _active_chat_streams.get(stream_key) is cancellation:
                    _active_chat_streams.pop(stream_key, None)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _response_cache_scope(request: Request | None) -> str:
    """缓存以已认证主体隔离；无认证本机演示也使用独立固定范围。"""
    user_id = getattr(getattr(request, "state", None), "user_id", None)
    return str(user_id).strip() if user_id else "local-unauthenticated"


def _conversation_session_ref(session_id: str, request: Request | None) -> str:
    """认证主体与客户端会话共同确定内部上下文；公开 API 保持客户端编号。"""
    owner = getattr(getattr(request, "state", None), "user_id", None)
    normalized = session_id.strip()
    if not owner or not normalized or len(normalized) > 80:
        # 无效编号仍由既有 Memory 校验拒绝，不因摘要转换而变为合法编号。
        return session_id
    material = json.dumps([str(owner), normalized], ensure_ascii=False).encode("utf-8")
    return sha256(material).hexdigest()


def _conversation_turn_ref(turn_id: str, request: Request | None) -> str:
    """保持 UUID 幂等合同，并防止不同认证主体复用同一执行引用。"""
    owner = getattr(getattr(request, "state", None), "user_id", None)
    if not owner:
        return turn_id
    return str(uuid5(NAMESPACE_URL, json.dumps([str(owner), turn_id])))


@app.post("/api/v1/chat/streams/{client_turn_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
def cancel_chat_stream(client_turn_id: str, request: Request) -> Response:
    """请求停止一个活跃浏览器轮次；未知或已完成轮次保持幂等。"""
    if auth_service is not None:
        require_csrf(request)
    with _active_chat_streams_lock:
        cancellation = _active_chat_streams.get((_response_cache_scope(request), client_turn_id))
    if cancellation is not None:
        cancellation.set()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.delete(
    "/api/v1/chat/sessions/{session_id}/memory",
    response_model=MemoryClearResponse,
    summary="清除本次短期会话上下文",
)
def clear_chat_memory(session_id: str, request: Request) -> MemoryClearResponse:
    """只删除本进程的实体/偏好，不删除业务数据、导入记录或登录会话。"""
    if auth_service is not None:
        require_csrf(request)
    try:
        cleared = conversation_memory.clear(_conversation_session_ref(session_id, request))
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    return MemoryClearResponse(session_id=session_id, cleared=cleared)


# 原实现从只读 JSON 获取商品，无法显示已经导入的数据：
# return [ProductResponse(**item.__dict__) for item in commerce_store.search_products(keyword)]
_catalog_service = None


def _require_catalog():
    global _catalog_service
    if auth_service is None:
        raise HTTPException(status_code=503, detail="商品维护需要已配置的管理员登录与数据库。")
    if _catalog_service is None or _catalog_service.engine is not auth_service.engine:
        if not catalog_ready(auth_service.engine):
            raise HTTPException(
                status_code=503, detail="商品目录数据库尚未升级，请完成 0039 迁移后重启服务。"
            )
        _catalog_service = CatalogService(auth_service.engine)
    return _catalog_service


@app.get("/api/v1/catalog/config", summary="商品目录能力与来源")
def catalog_config():
    service = _require_catalog()
    sources = sorted(
        {
            r["source_system"]
            for r in service.list()
            if not r["source_system"].startswith("external__")
        }
        | {DEFAULT_CATALOG_SOURCE}
    )
    return {
        "default_source_system": DEFAULT_CATALOG_SOURCE,
        "sources": sources,
        "revision": service.revision(),
        "mode": "demo" if mock_system is not None else "workspace",
    }


@app.get("/api/v1/catalog/revision", summary="商品目录视图版本")
def catalog_revision():
    return {"revision": _require_catalog().revision()}


@app.get("/api/v1/catalog/imports", summary="商品相关导入记录")
def catalog_imports(task_id: UUID | None = Query(default=None)):
    return _require_catalog().imports(str(task_id) if task_id else "")


@app.get("/api/v1/products", summary="查询已发布商品目录")
def search_products(
    keyword: str = Query(default="", max_length=100),
    source_system: str = Query(default="", max_length=64),
    batch_id: UUID | None = Query(default=None),
):
    if auth_service is None and mock_system is not None:
        return [
            ProductResponse(**item.__dict__) for item in commerce_store.search_products(keyword)
        ]
    return _require_catalog().list(
        keyword, source_system, batch_id=str(batch_id) if batch_id else ""
    )


def _catalog_save(request, payload, key=None):
    require_csrf(request)
    try:
        service = _require_catalog()
        saved_key = service.save(
            payload.model_dump(),
            request.state.user_id,
            key=key,
            idempotency_key=request.headers.get("Idempotency-Key", "")[:128],
        )
        from app.query_response_cache import invalidate_cache_namespace

        cleanup = "completed"
        try:
            invalidate_cache_namespace("query-response")
        except Exception:
            cleanup = "failed"
        return {**service.get(saved_key), "cache_cleanup_state": cleanup}
    except CatalogError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from error


@app.post("/api/v1/products", status_code=201, summary="新增本系统商品资料")
def create_catalog_product(request: Request, payload: CreateCatalogProduct):
    return _catalog_save(request, payload)


@app.patch("/api/v1/products/{product_key}", summary="编辑本系统商品资料")
def edit_catalog_product(product_key: UUID, request: Request, payload: EditCatalogProduct):
    return _catalog_save(request, payload, key=str(product_key))


@app.get("/api/v1/products/{product_id}", summary="按目录身份或编号查询商品")
def get_product(product_id: str):
    if auth_service is not None:
        try:
            return _require_catalog().get(product_id)
        except CatalogError as error:
            raise HTTPException(status_code=error.status, detail=str(error)) from error
    product = commerce_store.get_product(product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到商品")
    return ProductResponse(**product.__dict__)


@app.get(
    "/api/v1/orders/{order_id}", response_model=OrderResponse, summary="按编号只读查询模拟订单"
)
def get_order(order_id: str) -> OrderResponse:
    order = commerce_store.get_order(order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到订单")
    return OrderResponse(**order.__dict__)
