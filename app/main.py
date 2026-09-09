"""NES-AI 前置问答能力独立演示版的 FastAPI 入口。"""

import os
from datetime import date
from pathlib import Path
from time import perf_counter
from uuid import uuid4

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
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint

from app.agent_runtime import AgentRuntimeRequest, runtime_from_environment
from app.ai_metrics import ai_runtime_metrics
from app.auth_service import (
    SESSION_COOKIE_NAME,
    AuthenticationError,
    AuthenticationService,
    service_from_environment,
)
from app.commerce import CommerceStore, catalog_source_from_environment
from app.document_store import MAX_DOCUMENT_BYTES, DocumentStore
from app.domain_services import domain_services_from_environment
from app.execution_records import recorder_from_environment
from app.import_admission import (
    ImportAdmissionError,
    ImportSubmission,
)
from app.import_admission import (
    service_from_environment as import_service_from_environment,
)
from app.import_metrics import ImportMetricsService
from app.import_status import ImportStatusService
from app.knowledge_store import (
    KnowledgeBasePublisher,
    KnowledgeDocumentInput,
    KnowledgeStoreError,
    authorized_rag_from_environment,
    knowledge_publisher_from_environment,
)
from app.memory import ConversationMemory
from app.mixed_analysis import MixedAnalysisService
from app.multi_agent_control_plane import (
    AgentDefinition,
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
from app.pi_rpc_gateway import pi_gateway_from_environment
from app.query_versions import resolve_current_published_data_version
from app.readiness import liveness, readiness
from app.schemas import (
    AgentDefinitionResponse,
    AgentEvalBaselineResponse,
    AgentPlanPreviewRequest,
    AgentPlanPreviewResponse,
    AgentRunDetailResponse,
    AgentRunSummaryResponse,
    AiMetricsSnapshotResponse,
    ApiMetricsSnapshotResponse,
    AuthSessionResponse,
    ChatRequest,
    ChatResponse,
    DocumentResponse,
    HealthResponse,
    ImportAdmissionResponse,
    ImportCompletedStepResponse,
    ImportMetricsSnapshotResponse,
    ImportTaskStatusResponse,
    KnowledgeBasePublishRequest,
    KnowledgeBasePublishResponse,
    KnowledgeBaseVersionSummaryResponse,
    LivenessResponse,
    LoginRequest,
    MemoryClearResponse,
    MetricEvidenceResponse,
    MultiAgentPlatformStatusResponse,
    OrderResponse,
    ProductResponse,
    RagEvidenceResponse,
    ReadinessResponse,
    SourceResponse,
    SystemStatusResponse,
    WorkflowDefinitionResponse,
    WorkflowPublishResponse,
    WorkflowStepResponse,
)
from app.service import EcommerceAssistant
from app.settings import bailian_rag_status, load_dotenv
from app.structured_metrics import service_from_environment as structured_metrics_from_environment
from app.supervisor_engine import SupervisorExecutionEngine
from app.tool_registry import create_read_only_tool_registry
from app.web_security import https_enabled, issue_csrf_cookie, require_csrf

app = FastAPI(
    title="NES-AI 电商智能问答 Core",
    description="意图路由、只读工具、会话记忆和可降级 RAG。",
    version="1.2.0",
)
load_dotenv()
configure_private_file_logging_from_environment()
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
store = DocumentStore(Path("data"))
commerce_store = CommerceStore(Path("data"), catalog_source=catalog_source_from_environment())
conversation_memory = ConversationMemory()
structured_metrics = structured_metrics_from_environment()
authorized_rag = authorized_rag_from_environment()
knowledge_publisher = knowledge_publisher_from_environment()
domain_services = domain_services_from_environment()
assistant = EcommerceAssistant(
    store,
    commerce_store,
    conversation_memory,
    structured_metrics=structured_metrics,
    authorized_rag=authorized_rag,
    mixed_analysis=(
        MixedAnalysisService(structured_metrics, authorized_rag)
        if structured_metrics is not None and authorized_rag is not None
        else None
    ),
    execution_recorder=recorder_from_environment(),
)
pi_tool_registry = create_read_only_tool_registry(
    commerce=commerce_store,
    structured_metrics=structured_metrics,
    authorized_rag=authorized_rag,
    finance_metrics=domain_services.finance_metrics if domain_services is not None else None,
    crm_metrics=domain_services.crm_metrics if domain_services is not None else None,
    snapshot_services=domain_services.snapshot_services if domain_services is not None else None,
)
pi_gateway = pi_gateway_from_environment(tool_registry=pi_tool_registry)
multi_agent_definition_store: MultiAgentDefinitionStore | None = store_from_environment()
multi_agent_control_plane = (
    multi_agent_definition_store.control_plane()
    if multi_agent_definition_store is not None
    else control_plane_from_environment()
)
multi_agent_run_recorder = run_recorder_from_environment()


def _reload_engines() -> None:
    """工作流发布后重建固定图与 Supervisor 引擎，使新定义即时生效。"""
    global multi_agent_engine, multi_agent_supervisor_engine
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
        and os.getenv("QA_CORE_AGENT_RUNTIME", "qa_core").strip().lower() == "supervisor"
        else None
    )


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
        snapshot_services=domain_services.snapshot_services if domain_services is not None else None,
    )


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
    and os.getenv("QA_CORE_AGENT_RUNTIME", "qa_core").strip().lower() == "supervisor"
    else None
)
agent_runtime = runtime_from_environment(
    assistant,
    pi_gateway=pi_gateway,
    multi_agent_engine=multi_agent_engine,
    supervisor_engine=multi_agent_supervisor_engine,
)
auth_service = service_from_environment()
import_admission = import_service_from_environment()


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
                response = _authenticate_api_request(request)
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
    """配置认证数据库后保护业务查询与资料接口。"""
    if auth_service is None:
        return False
    return request.url.path in {
        "/chat",
        "/documents",
        "/api/v1/chat",
        "/api/v1/documents",
        "/api/v1/imports",
        "/api/v1/knowledge-bases",
    } or request.url.path.startswith(
        (
            "/api/v1/chat/sessions/",
            "/api/v1/products",
            "/api/v1/orders",
            "/api/v1/imports",
            "/api/v1/agents",
            "/api/v1/agent-runs",
            "/api/v1/workflows",
            "/api/v1/agent-plans",
        )
    )


def _authenticate_api_request(request: Request) -> Response | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return _error_response(
            request, status_code=status.HTTP_401_UNAUTHORIZED, detail="需要登录。"
        )
    try:
        request.state.user_id = auth_service.authenticated_user(token)  # type: ignore[union-attr]
    except AuthenticationError:
        return _error_response(
            request,
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录状态无效或已过期，请重新登录。",
        )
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
    return _error_response(request, status_code=error.status_code, detail=detail)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, _: RequestValidationError) -> JSONResponse:
    """不向页面返回字段结构、值或框架校验细节。"""
    return _error_response(
        request,
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail="请求参数不符合要求，请检查后重试。",
    )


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


@app.post("/api/v1/auth/login", response_model=AuthSessionResponse, summary="管理员登录")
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
    return AuthSessionResponse(user_id=session.user_id)


@app.post("/api/v1/auth/logout", status_code=status.HTTP_204_NO_CONTENT, summary="退出登录")
def logout(request: Request, response: Response) -> Response:
    require_csrf(request)
    service = _require_auth_service()
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        service.logout(token)
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    response.delete_cookie("qa_core_csrf", path="/")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@app.get("/api/v1/auth/me", response_model=AuthSessionResponse, summary="当前登录状态")
def current_user(request: Request) -> AuthSessionResponse:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="需要登录。")
    try:
        user_id = _require_auth_service().authenticated_user(token)
    except AuthenticationError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="需要登录。") from None
    return AuthSessionResponse(user_id=user_id)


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
) -> ImportAdmissionResponse:
    """先持久化待处理任务，再向受控队列投递其内部 ID。"""
    require_csrf(request)
    if len(files) != len(entity_kinds):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="文件类型参数不匹配。"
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
            ),
            staged_files=staged_files,
            correlation_id=_correlation_id(request),
        )
        if result.reused:
            storage.remove(staged_files)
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
            documents=tuple(
                KnowledgeDocumentInput(
                    source_name=document.source_name,
                    document_kind=document.document_kind,
                    text=document.text,
                    authorization_scope_ref=document.authorization_scope_ref,
                )
                for document in payload.documents
            ),
        )
    except KnowledgeStoreError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="资料或版本信息不符合发布规则。",
        ) from error
    return KnowledgeBasePublishResponse(
        knowledge_base_version_id=publication.knowledge_base_version_id,
        version_key=publication.version_key,
        document_count=publication.document_count,
    )


@app.get(
    "/api/v1/knowledge-bases",
    response_model=list[KnowledgeBaseVersionSummaryResponse],
    summary="查看授权知识库版本",
)
def list_knowledge_bases(
    request: Request, limit: int = Query(default=20, ge=1, le=50)
) -> list[KnowledgeBaseVersionSummaryResponse]:
    """仅返回版本与资料登记摘要，不返回正文、内容指纹或检索文本。"""
    versions = _require_knowledge_publisher().list_versions(limit=limit)
    return [
        KnowledgeBaseVersionSummaryResponse(
            knowledge_base_version_id=version.knowledge_base_version_id,
            version_key=version.version_key,
            visibility_state=version.visibility_state,
            published_at=version.published_at,
            retired_at=version.retired_at,
            documents=[
                {
                    "source_name": document.source_name,
                    "document_kind": document.document_kind,
                    "authorization_scope_ref": document.authorization_scope_ref,
                }
                for document in version.documents
            ],
        )
        for version in versions
    ]


@app.get(
    "/api/v1/imports/tasks",
    response_model=list[ImportTaskStatusResponse],
    summary="查看当前管理员的导入任务状态",
)
def list_import_tasks(
    request: Request, limit: int = Query(default=20, ge=1, le=50)
) -> list[ImportTaskStatusResponse]:
    """仅展示当前管理员创建的任务，不返回文件或业务数据。"""
    statuses = _require_import_status_service().list_for_user(request.state.user_id, limit=limit)
    return [
        ImportTaskStatusResponse(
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
        )
        for task_status in statuses
    ]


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
        version="1.2.0",
        llm_required=False,
        cloud_rag_configured=configured,
        cloud_rag_status=rag_status,
    )


@app.get("/api/v1/health/live", response_model=LivenessResponse, summary="进程存活检查")
def health_live() -> LivenessResponse:
    return liveness()


@app.get("/ready", response_model=ReadinessResponse, summary="依赖就绪检查（兼容入口）")
@app.get("/api/v1/health/ready", response_model=ReadinessResponse, summary="当前范围依赖就绪检查")
def health_ready() -> ReadinessResponse:
    return readiness()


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
    if multi_agent_engine is not None:
        status["workflow_execution_state"] = "fixed_graph_ready"
    return MultiAgentPlatformStatusResponse(**status)


@app.get(
    "/api/v1/agents",
    response_model=list[AgentDefinitionResponse],
    summary="查看已登记 Agent",
)
def list_agent_definitions() -> list[AgentDefinitionResponse]:
    return [_agent_definition_response(agent) for agent in multi_agent_control_plane.list_agents()]


@app.post(
    "/api/v1/workflows/{workflow_key}/publish",
    response_model=WorkflowPublishResponse,
    status_code=status.HTTP_201_CREATED,
    summary="发布工作流草稿为 registered",
)
def publish_workflow_definition(workflow_key: str, request: Request) -> WorkflowPublishResponse:
    """发布后立即重载控制面注册表；未配置 PostgreSQL 时明确 503。"""
    require_csrf(request)
    global multi_agent_control_plane
    if multi_agent_definition_store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="工作流定义存储尚未配置（需要 PostgreSQL）。",
        )
    try:
        multi_agent_definition_store.publish_workflow(workflow_key=workflow_key)
    except MultiAgentStoreError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="工作流发布规则未满足。"
        ) from error
    multi_agent_control_plane = multi_agent_definition_store.control_plane()
    _reload_engines()
    return WorkflowPublishResponse(workflow_key=workflow_key, state="registered")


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
        steps=[
            {
                "step_key": step["step_key"],
                "agent_key": step["agent_key"],
                "step_state": step["step_state"],
                "elapsed_ms": step["elapsed_ms"],
                "reason_code": step["reason_code"],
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


def _agent_definition_response(agent: AgentDefinition) -> AgentDefinitionResponse:
    return AgentDefinitionResponse(
        agent_key=agent.agent_key,
        display_name=agent.display_name,
        description=agent.description,
        role=agent.role.value,
        version=agent.version,
        state=agent.state.value,
        domain=agent.domain,
        tool_names=list(agent.tool_names),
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
    return DocumentResponse(**document.__dict__)


@app.get("/documents", response_model=list[DocumentResponse], summary="查看文档（兼容入口）")
@app.get("/api/v1/documents", response_model=list[DocumentResponse], summary="查看文档")
def list_documents() -> list[DocumentResponse]:
    return [DocumentResponse(**document.__dict__) for document in store.list()]


@app.post("/chat", response_model=ChatResponse, summary="电商问答（兼容入口）")
@app.post("/api/v1/chat", response_model=ChatResponse, summary="电商问答与只读工具路由")
def chat(request: ChatRequest) -> ChatResponse:
    try:
        execution = agent_runtime.run(
            AgentRuntimeRequest(session_id=request.session_id, question=request.question)
        )
        result = execution.result
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from error
    return ChatResponse(
        answer=result.answer,
        sources=[
            SourceResponse(
                filename=source.source,
                position=source.position,
                text=source.text,
                score=source.score,
                document_version_id=source.document_version_id,
            )
            for source in result.sources
        ],
        tool_name=result.tool_name,
        tool_argument=result.tool_argument,
        session_id=result.session_id,
        intent=result.decision.intent.value,
        routing_reason=result.decision.reason,
        routing_reason_code=result.decision.reason_code,
        resolved_question=result.resolved_question,
        answer_mode=result.answer_mode,
        needs_human_confirmation=result.needs_human_confirmation,
        memory_facts=result.memory_facts or {},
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
    )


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
        cleared = conversation_memory.clear(session_id)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    return MemoryClearResponse(session_id=session_id, cleared=cleared)


@app.get("/api/v1/products", response_model=list[ProductResponse], summary="只读查询商品")
def search_products(keyword: str = Query(default="", max_length=100)) -> list[ProductResponse]:
    return [ProductResponse(**item.__dict__) for item in commerce_store.search_products(keyword)]


@app.get(
    "/api/v1/products/{product_id}", response_model=ProductResponse, summary="按编号只读查询商品"
)
def get_product(product_id: str) -> ProductResponse:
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
