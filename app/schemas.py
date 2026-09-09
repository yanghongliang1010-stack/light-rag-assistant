"""FastAPI 接口的输入与输出格式。"""

from datetime import date, datetime

from pydantic import BaseModel, Field


class DocumentResponse(BaseModel):
    id: str
    filename: str
    chunk_count: int


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1_000, description="要向知识库提问的问题")
    session_id: str = Field(
        default="demo-session", min_length=1, max_length=80, description="用于隔离上下文的会话编号"
    )


class SourceResponse(BaseModel):
    filename: str
    position: int
    text: str
    score: float
    document_version_id: str | None = None


class MetricEvidenceResponse(BaseModel):
    metric: str
    formula: str
    business_dates: list[date]
    data_version_id: str
    data_version_key: str
    source_system: str
    status_filter: str
    currency: str | None = None


class RagEvidenceResponse(BaseModel):
    knowledge_base_version_id: str
    knowledge_base_version_key: str
    retrieval_contract_version: str
    retrieval_mode: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceResponse]
    tool_name: str | None = None
    tool_argument: str | None = None
    session_id: str = "demo-session"
    intent: str = "knowledge_qa"
    routing_reason: str = ""
    routing_reason_code: str = ""
    resolved_question: str = ""
    answer_mode: str = "local_tool"
    needs_human_confirmation: bool = False
    memory_facts: dict[str, str] = Field(default_factory=dict)
    retrieval_mode: str = "not_applicable"
    rerank_applied: bool = False
    degraded_reason: str | None = None
    metric_evidence: MetricEvidenceResponse | None = None
    rag_evidence: RagEvidenceResponse | None = None
    agent_runtime: str = "qa_core"
    agent_runtime_ref: str = "qa-core-native-v1"


class MemoryClearResponse(BaseModel):
    """短期会话 Memory 的清除结果；不返回已删除内容。"""

    session_id: str
    cleared: bool


class ProductResponse(BaseModel):
    product_id: str
    name: str
    price: float
    stock: int
    status: str
    description: str


class OrderResponse(BaseModel):
    order_id: str
    product_id: str
    product_name: str
    amount: float
    status: str
    logistics: str


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    llm_required: bool
    cloud_rag_configured: bool = False
    cloud_rag_status: str = ""


class LivenessResponse(BaseModel):
    status: str
    service: str
    version: str


class DependencyStatusResponse(BaseModel):
    name: str
    state: str
    required: bool
    reason: str


class ReadinessResponse(BaseModel):
    status: str
    environment: str
    profile: str
    components: list[DependencyStatusResponse]


class ApiMetricLatencyResponse(BaseModel):
    sample_count: int
    average_ms: float | None = None
    min_ms: int | None = None
    max_ms: int | None = None
    p50_upper_bound_ms: int | None = None
    p95_upper_bound_ms: int | None = None


class ApiMetricSeriesResponse(BaseModel):
    endpoint_group: str
    http_status_class: str
    outcome: str
    request_count: int


class ApiMetricsSnapshotResponse(BaseModel):
    """不含请求或业务明细的 API 运行聚合快照。"""

    window_started_at: datetime
    total_requests: int
    client_error_requests: int
    server_error_requests: int
    client_error_rate: float
    server_error_rate: float
    latency: ApiMetricLatencyResponse
    request_series: list[ApiMetricSeriesResponse]


class ImportMetricsSnapshotResponse(BaseModel):
    """不含任务或文件标识的导入运行指标。"""

    observed_at: datetime
    completed_task_count: int
    failed_task_count: int
    terminal_task_count: int
    success_rate: float
    failure_rate: float
    queue_depth: int
    active_task_count: int
    oldest_pending_seconds: int | None = None
    state_counts: dict[str, int]


class AiMetricsSnapshotResponse(BaseModel):
    """不含问题、文档、模型文本或缓存键的 RAG/模型聚合指标。"""

    query_count: int
    degraded_response_count: int
    degraded_response_rate: float
    rag_search_count: int
    rag_no_result_count: int
    rag_no_result_rate: float
    rag_unavailable_count: int
    model_success_count: int
    model_failure_count: int
    model_failure_by_mode: dict[str, int]
    model_not_configured_count: int
    model_usage_reported_count: int
    model_usage_unreported_count: int
    model_prompt_tokens: int
    model_completion_tokens: int
    cache_hits: int
    cache_misses: int
    cache_hit_rate: float
    cache_by_kind: dict[str, dict[str, int]]


class SystemStatusResponse(BaseModel):
    """供 Web 页面展示的当前数据与降级边界，不包含业务明细。"""

    data_date: str | None = None
    data_batch: str | None = None
    data_mode: str
    degraded: bool
    degradation_reason: str


class AgentDefinitionResponse(BaseModel):
    """公开的 Agent 版本与最小权限合同。"""

    agent_key: str
    display_name: str
    description: str
    role: str
    version: str
    state: str
    domain: str
    tool_names: list[str]
    model_policy: str
    can_delegate: bool
    can_write: bool


class WorkflowStepResponse(BaseModel):
    step_key: str
    agent_key: str
    depends_on: list[str]
    required: bool
    timeout_ms: int


class WorkflowDefinitionResponse(BaseModel):
    """公开的固定工作流版本，不包含 Prompt 或运行数据。"""

    workflow_key: str
    display_name: str
    description: str
    version: str
    state: str
    domain: str
    route_intents: list[str]
    execution_mode: str
    steps: list[WorkflowStepResponse]


class AgentEvalBaselineResponse(BaseModel):
    contract_version: str
    generated_at: str
    case_count: int
    route_accuracy: float
    tool_success_rate: float
    evidence_completeness: float
    model_called: bool
    estimated_cost_usd: float
    total_elapsed_ms: int
    failed_shapes: list[str]


class WorkflowPublishResponse(BaseModel):
    workflow_key: str
    state: str


class AgentRunStepResponse(BaseModel):
    step_key: str
    agent_key: str
    step_state: str
    elapsed_ms: int
    reason_code: str | None = None


class AgentRunSummaryResponse(BaseModel):
    run_id: str
    workflow_key: str
    workflow_version: str
    route_intent: str
    execution_mode: str
    answer_mode: str
    reason_code: str | None = None
    run_state: str
    total_elapsed_ms: int
    model_called: bool
    created_at: datetime


class AgentRunDetailResponse(AgentRunSummaryResponse):
    steps: list[AgentRunStepResponse]


class DomainStatusResponse(BaseModel):
    domain: str
    label: str
    registered_agent_count: int
    workflow_count: int


class MultiAgentPlatformStatusResponse(BaseModel):
    deployment_mode: str
    registry_contract_version: str
    control_plane_state: str
    workflow_execution_state: str
    registered_agent_count: int
    registered_workflow_count: int
    domains: list[DomainStatusResponse]


class AgentPlanPreviewRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1_000)


class AgentPlanPreviewResponse(BaseModel):
    """无输入正文的路由与执行图预览；不代表执行已经发生。"""

    route_intent: str
    reason_code: str
    workflow_key: str | None = None
    workflow_version: str | None = None
    execution_mode: str
    steps: list[WorkflowStepResponse]


class LoginRequest(BaseModel):
    login_name: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=12, max_length=256)


class AuthSessionResponse(BaseModel):
    user_id: str
    status: str = "authenticated"


class ImportAdmissionResponse(BaseModel):
    """已接收的导入任务摘要；不返回路径、文件名或业务内容。"""

    batch_id: str
    task_id: str
    state: str
    dispatch_state: str
    reused: bool = False


class KnowledgeDocumentPublishInput(BaseModel):
    source_name: str = Field(min_length=3, max_length=256)
    document_kind: str = Field(min_length=3, max_length=32)
    text: str = Field(min_length=1, max_length=200_000)
    authorization_scope_ref: str = Field(min_length=3, max_length=128)


class KnowledgeBasePublishRequest(BaseModel):
    version_key: str = Field(min_length=3, max_length=128)
    documents: list[KnowledgeDocumentPublishInput] = Field(min_length=1, max_length=20)


class KnowledgeBasePublishResponse(BaseModel):
    knowledge_base_version_id: str
    version_key: str
    document_count: int


class KnowledgeDocumentSummaryResponse(BaseModel):
    source_name: str
    document_kind: str
    authorization_scope_ref: str


class KnowledgeBaseVersionSummaryResponse(BaseModel):
    knowledge_base_version_id: str
    version_key: str
    visibility_state: str
    published_at: datetime | None = None
    retired_at: datetime | None = None
    documents: list[KnowledgeDocumentSummaryResponse]


class ImportCompletedStepResponse(BaseModel):
    key: str
    label: str
    completed_at: datetime


class ImportTaskStatusResponse(BaseModel):
    """任务页面使用的受控状态；不包含文件、路径、数据或内部错误。"""

    task_id: str
    batch_id: str
    state: str
    state_label: str
    attempt_no: int
    created_at: datetime
    state_changed_at: datetime
    finished_at: datetime | None = None
    completed_step_count: int
    total_step_count: int
    latest_completed_step: ImportCompletedStepResponse | None = None
    completed_steps: list[ImportCompletedStepResponse]
    failed_step: str | None = None
    failure_message: str | None = None
    recommended_action: str | None = None
