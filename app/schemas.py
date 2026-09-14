"""FastAPI 接口的输入与输出格式。"""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentResponse(BaseModel):
    id: str
    filename: str
    chunk_count: int


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1_000, description="要向知识库提问的问题")
    session_id: str = Field(
        default="demo-session", min_length=1, max_length=80, description="用于隔离上下文的会话编号"
    )


class ChatStreamRequest(ChatRequest):
    """流式会话只携带客户端生成的随机轮次引用，不携带额外正文。"""

    client_turn_id: str = Field(
        min_length=36,
        max_length=36,
        pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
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


class SessionContextResponse(BaseModel):
    """可显示的会话承接状态；不包含问题、回答或任何业务数值。"""

    active_intent: str | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    tool_names: list[str] = Field(default_factory=list)


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceResponse]
    tool_name: str | None = None
    tool_names: list[str] = Field(default_factory=list)
    tool_argument: str | None = None
    session_id: str = "demo-session"
    intent: str = "knowledge_qa"
    routing_reason: str = ""
    routing_reason_code: str = ""
    resolved_question: str = ""
    answer_mode: str = "local_tool"
    needs_human_confirmation: bool = False
    memory_facts: dict[str, str] = Field(default_factory=dict)
    session_context: SessionContextResponse = Field(default_factory=SessionContextResponse)
    retrieval_mode: str = "not_applicable"
    rerank_applied: bool = False
    degraded_reason: str | None = None
    metric_evidence: MetricEvidenceResponse | None = None
    rag_evidence: RagEvidenceResponse | None = None
    agent_runtime: str = "qa_core"
    agent_runtime_ref: str = "qa-core-native-v1"
    execution_id: str | None = None
    agent_run_id: str | None = None


class FeedbackSubmitRequest(BaseModel):
    """反馈只接收分类与安全引用，禁止问题、答案或任意自由文本。"""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=80)
    feedback_kind: str = Field(pattern=r"^(helpful|needs_improvement)$")
    category: str = Field(
        default="other",
        pattern=r"^(answer_quality|routing|evidence|data_freshness|ui|other)$",
    )
    agent_run_id: str | None = Field(default=None, min_length=1, max_length=36)
    execution_id: str | None = Field(default=None, min_length=1, max_length=36)


class FeedbackStatusUpdateRequest(BaseModel):
    status: str = Field(pattern=r"^(open|in_review|resolved|dismissed)$")
    expected_row_version: int = Field(ge=1)
    resolution_code: str | None = Field(default=None, min_length=1, max_length=64)


class FeedbackResponse(BaseModel):
    feedback_id: str
    session_id: str
    agent_run_id: str | None = None
    execution_id: str | None = None
    feedback_kind: str
    category: str
    status: str
    created_by_username: str
    assigned_to_username: str | None = None
    resolution_code: str | None = None
    row_version: int
    created_at: datetime
    updated_at: datetime
    persistence: str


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


class OperationalTrendPointResponse(BaseModel):
    observed_hour: datetime
    metric_key: str
    metric_value: int


class OperationalAlertResponse(BaseModel):
    alert_id: str
    alert_key: str
    dimension_type: str
    dimension_key: str
    rule_key: str
    severity: str
    status: str
    occurrence_count: int
    first_seen_at: datetime
    last_seen_at: datetime
    recovered_at: datetime | None = None
    acknowledged_by_username: str | None = None
    row_version: int


class OperationalAlertAcknowledgeRequest(BaseModel):
    expected_row_version: int = Field(ge=1)


class ImprovementCandidateResponse(BaseModel):
    candidate_id: str
    source_kind: str
    source_ref: str
    category: str
    regression_tag: str
    release_risk: str
    status: str
    approved_by_username: str | None = None
    baseline_ref: str | None = None
    row_version: int
    created_at: datetime
    updated_at: datetime


class ImprovementCandidateActionRequest(BaseModel):
    action: str = Field(pattern=r"^(approve|dismiss|include_in_baseline)$")
    expected_row_version: int = Field(ge=1)


class SystemStatusResponse(BaseModel):
    """供 Web 页面展示的当前数据与降级边界，不包含业务明细。"""

    data_date: str | None = None
    data_batch: str | None = None
    data_mode: str
    degraded: bool
    degradation_reason: str


class AgentSkillResponse(BaseModel):
    """Studio 可展示的 Agent Skill 摘要，不返回正文。"""

    name: str
    title: str
    description: str
    source_path: str
    revision: str


class AgentDefinitionResponse(BaseModel):
    """公开的 Agent 版本、最小权限和 Skill 维护摘要。"""

    agent_key: str
    display_name: str
    description: str
    role: str
    version: str
    state: str
    row_version: int | None = None
    domain: str
    tool_names: list[str]
    skill_names: list[str]
    skills: list[AgentSkillResponse]
    model_policy: str
    can_delegate: bool
    can_write: bool


class WorkflowStepResponse(BaseModel):
    step_key: str
    agent_key: str
    depends_on: list[str]
    required: bool
    timeout_ms: int
    max_attempts: int


class WorkflowDefinitionResponse(BaseModel):
    """公开的固定工作流版本，不包含 Prompt 或运行数据。"""

    workflow_key: str
    display_name: str
    description: str
    version: str
    state: str
    domain: str
    row_version: int | None = None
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
    version: str | None = None
    row_version: int | None = None


class WorkflowPublishRequest(BaseModel):
    """发布时携带页面读取到的版本，避免并发覆盖。"""

    expected_row_version: int | None = Field(default=None, ge=1)


class ReleaseBaselineRequest(BaseModel):
    """把治理启用前的已发布版本显式登记为可回滚基线。"""

    workflow_version: str = Field(pattern=r"^v[1-9][0-9]*$")
    expected_workflow_row_version: int = Field(ge=1)


class ReleaseCandidateCreateRequest(BaseModel):
    """候选只引用已保存草稿；门禁结果不可由客户端提交。"""

    workflow_version: str = Field(pattern=r"^v[1-9][0-9]*$")
    expected_workflow_row_version: int = Field(ge=1)


class ReleaseActionRequest(BaseModel):
    expected_row_version: int = Field(ge=1)


class ReleaseRolloutRequest(ReleaseActionRequest):
    percent: int = Field(ge=10, le=100)


class ReleaseHealthRequest(BaseModel):
    """健康信号只接受布尔结果与固定原因码，不接受运行正文。"""

    healthy: bool
    reason_code: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_]{2,80}$")


class ReleaseEventResponse(BaseModel):
    event_id: str
    event_type: str
    reason_code: str | None = None
    metadata: dict[str, object]
    created_at: datetime


class ReleaseCandidateResponse(BaseModel):
    release_id: str
    workflow_key: str
    workflow_version: str
    workflow_row_version: int
    state: str
    baseline_ref: str
    reviewed_contract_ref: str | None = None
    effective_from: datetime | None = None
    gate_summary: dict[str, object]
    approved_by_username: str | None = None
    approved_at: datetime | None = None
    rollout_percent: int
    stable_release_id: str | None = None
    rollback_reason: str | None = None
    health_failure_count: int
    row_version: int
    created_at: datetime
    updated_at: datetime


class ReleaseCandidateDetailResponse(ReleaseCandidateResponse):
    events: list[ReleaseEventResponse]


class WorkflowDraftCreateRequest(BaseModel):
    """基于既有版本创建元数据草稿；执行图和权限保持从来源版本继承。"""

    source_version: str = Field(pattern=r"^v[1-9][0-9]*$")
    version: str = Field(pattern=r"^v[1-9][0-9]*$")
    display_name: str = Field(min_length=1, max_length=128)
    description: str = Field(min_length=1, max_length=512)


class AgentDraftCreateRequest(BaseModel):
    """Agent 在线草稿只维护展示字段；能力字段不能由网页提交。"""

    source_version: str = Field(pattern=r"^v[1-9][0-9]*$")
    version: str = Field(pattern=r"^v[1-9][0-9]*$")
    display_name: str = Field(min_length=1, max_length=128)
    description: str = Field(min_length=1, max_length=512)


class AgentLifecycleCandidateCreateRequest(BaseModel):
    agent_version: str = Field(pattern=r"^v[1-9][0-9]*$")
    expected_agent_row_version: int = Field(ge=1)
    effective_from: datetime


class AgentLifecycleBaselineRequest(BaseModel):
    agent_version: str = Field(pattern=r"^v[1-9][0-9]*$")
    expected_agent_row_version: int = Field(ge=1)


class AgentValidationResponse(BaseModel):
    agent_key: str
    version: str
    valid: bool
    checks: list[str]


class WriteOperationPreviewRequest(BaseModel):
    """未来写操作只允许请求固定动作标识和客户端幂等 UUID，不收业务参数。"""

    operation_key: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    idempotency_key: str


class WriteOperationPreviewResponse(BaseModel):
    operation_key: str
    idempotency_ref: str
    execution_allowed: bool
    reason_code: str
    required_checkpoints: list[str]
    compensation_contract_required: bool
    contract_version: str


class WorkflowValidationResponse(BaseModel):
    workflow_key: str
    version: str
    valid: bool
    checks: list[str]


class WorkflowDiffResponse(BaseModel):
    workflow_key: str
    from_version: str
    to_version: str
    changed_fields: list[str]
    execution_graph_changed: bool


class AgentRunStepResponse(BaseModel):
    step_key: str
    agent_key: str
    step_state: str
    elapsed_ms: int
    reason_code: str | None = None
    tool_name: str | None = None
    retry_count: int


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
    parent_run_id: str | None = None
    idempotency_ref: str | None = None
    release_ref: str | None = None
    execution_agent_key: str | None = None
    policy_ref: str | None = None
    skill_revisions: list[str]
    tool_elapsed_ms: int
    retry_count: int
    model_latency_ms: int | None = None
    token_status: str
    cost_status: str
    degraded_path: str | None = None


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
    active_runtime: str
    active_runtime_ref: str
    run_recording_state: str
    definition_store_state: str
    registered_agent_count: int
    registered_workflow_count: int
    registered_skill_count: int
    registered_tool_count: int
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


class ImportPreviewFileResponse(BaseModel):
    entity_kind: str
    expected_field_count: int
    present_expected_field_count: int
    missing_field_count: int
    unexpected_field_count: int
    sampled_row_count: int
    content_truncated: bool
    preview_state: str


class ImportPreviewResponse(BaseModel):
    valid: bool
    dry_run: bool
    file_results: list[ImportPreviewFileResponse]
    quality_checks: list[str]
    publish_checkpoint: str


class ImportTaskActionResponse(BaseModel):
    task_id: str
    state: str
    dispatch_state: str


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
    can_retry: bool = False
    can_cancel: bool = False
