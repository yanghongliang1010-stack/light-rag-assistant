# =============================================================================
# QA Core 模块说明：backend/app/multi_agent_control_plane.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""本地多 Agent 控制面：版本化注册表与不执行工具的计划预览。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from app.agent_skill_registry import skill_names_for, validate_skill_assignment
from app.routing import Intent, route_question

REGISTRY_CONTRACT_VERSION = "multi-agent-registry-v1"
LOCAL_DEPLOYMENT_MODE = "local_single_workspace"
EXPECTED_REGISTRY_COUNTS = {
    "agents": 13,
    "workflows": 9,
    "skills": 26,
    "tools": 11,
}
ALLOWED_READ_ONLY_TOOLS = frozenset(
    {
        "query_metric",
        "search_authorized_knowledge",
        "get_product",
        "list_inventory",
        "get_product_performance",
        "get_order_snapshot",
        # 阶段 14：财务 / CRM 指标与域单据快照只读工具
        "query_finance_metric",
        "query_crm_metric",
        "get_expense_snapshot",
        "get_lead_snapshot",
        "get_refund_snapshot",
    }
)
# 阶段 14：业务域目录。定义与运行记录都归属一个域；域决定证据 Agent 与数据来源。
DOMAIN_RETAIL_OPS = "retail_ops"
DOMAIN_FINANCE = "finance"
DOMAIN_SALES_CRM = "sales_crm"
DOMAIN_CUSTOMER_SERVICE = "customer_service"
DOMAIN_DATA_ANALYSIS = "data_analysis"
DOMAIN_KEYS = (
    DOMAIN_RETAIL_OPS,
    DOMAIN_FINANCE,
    DOMAIN_SALES_CRM,
    DOMAIN_CUSTOMER_SERVICE,
    DOMAIN_DATA_ANALYSIS,
)
DOMAIN_LABELS = {
    DOMAIN_RETAIL_OPS: "零售运营",
    DOMAIN_FINANCE: "财务",
    DOMAIN_SALES_CRM: "销售 CRM",
    DOMAIN_CUSTOMER_SERVICE: "智能客服",
    DOMAIN_DATA_ANALYSIS: "数据分析",
}
_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9-]{1,63}$")
_VERSION_PATTERN = re.compile(r"^v[1-9][0-9]*$")


class AgentRole(str, Enum):
    COORDINATOR = "coordinator"
    EVIDENCE_SPECIALIST = "evidence_specialist"
    GUARD = "guard"
    COMPOSER = "composer"


class ModelPolicy(str, Enum):
    DETERMINISTIC_ONLY = "deterministic_only"
    APPROVED_PROVIDER_OPTIONAL = "approved_provider_optional"


class DefinitionState(str, Enum):
    """定义生命周期：仅 registered 可执行；superseded 保留版本但不可再被选择。"""

    REGISTERED = "registered"
    DRAFT = "draft"
    SUPERSEDED = "superseded"


@dataclass(frozen=True)
class AgentDefinition:
    agent_key: str
    display_name: str
    description: str
    role: AgentRole
    version: str
    state: DefinitionState
    domain: str = DOMAIN_RETAIL_OPS
    tool_names: tuple[str, ...] = ()
    skill_names: tuple[str, ...] = ()
    model_policy: ModelPolicy = ModelPolicy.DETERMINISTIC_ONLY
    can_delegate: bool = False
    can_write: bool = False
    # 数据库存储的不可变版本才有该值；代码默认注册表保持 None。
    row_version: int | None = None


@dataclass(frozen=True)
class WorkflowStepDefinition:
    step_key: str
    agent_key: str
    depends_on: tuple[str, ...] = ()
    required: bool = True
    timeout_ms: int = 3_000
    # 只读证据步骤可声明最多两次尝试；默认一次，避免对 Guard/Composer 或未知
    # 操作隐式重跑。注册表仍拒绝任何写工具，因此重试保持幂等。
    max_attempts: int = 1


@dataclass(frozen=True)
class WorkflowDefinition:
    workflow_key: str
    display_name: str
    description: str
    version: str
    state: DefinitionState
    route_intents: tuple[Intent, ...]
    steps: tuple[WorkflowStepDefinition, ...]
    execution_mode: str = "fixed_graph"
    domain: str = DOMAIN_RETAIL_OPS
    # PostgreSQL 已持久化定义才有该值；代码内默认注册表保持 None。
    row_version: int | None = None


@dataclass(frozen=True)
class ExecutionPlanPreview:
    route_intent: Intent
    reason_code: str
    workflow: WorkflowDefinition | None
    execution_mode: str
    steps: tuple[WorkflowStepDefinition, ...]


class LocalMultiAgentControlPlane:
    """保存只读定义，并按既有路由返回固定图预览。"""

    def __init__(
        self,
        *,
        agents: tuple[AgentDefinition, ...],
        workflows: tuple[WorkflowDefinition, ...],
    ) -> None:
        self._agents = self._validate_agents(agents)
        self._workflows = self._validate_workflows(workflows)
        self._workflow_by_intent = self._index_workflows_by_intent(self._workflows)

    def list_agents(self) -> tuple[AgentDefinition, ...]:
        return tuple(self._agents[key] for key in sorted(self._agents))

    def list_workflows(self) -> tuple[WorkflowDefinition, ...]:
        return tuple(self._workflows[key] for key in sorted(self._workflows))

    def platform_status(self) -> dict[str, object]:
        """明确区分已可用的控制面与尚未实现的执行引擎，并按域统计。"""
        agents_by_domain: dict[str, int] = {}
        workflows_by_domain: dict[str, int] = {}
        for agent in self._agents.values():
            agents_by_domain[agent.domain] = agents_by_domain.get(agent.domain, 0) + 1
        for workflow in self._workflows.values():
            workflows_by_domain[workflow.domain] = workflows_by_domain.get(workflow.domain, 0) + 1
        return {
            "deployment_mode": LOCAL_DEPLOYMENT_MODE,
            "registry_contract_version": REGISTRY_CONTRACT_VERSION,
            "control_plane_state": "ready",
            "workflow_execution_state": "not_implemented",
            "registered_agent_count": len(self._agents),
            "registered_workflow_count": len(self._workflows),
            "registered_skill_count": sum(
                len(agent.skill_names) for agent in self._agents.values()
            ),
            "registered_tool_count": len(ALLOWED_READ_ONLY_TOOLS),
            "domains": [
                {
                    "domain": domain,
                    "label": DOMAIN_LABELS[domain],
                    "registered_agent_count": agents_by_domain.get(domain, 0),
                    "workflow_count": workflows_by_domain.get(domain, 0),
                }
                for domain in DOMAIN_KEYS
            ],
        }

    def preview(self, question: str) -> ExecutionPlanPreview:
        """只生成执行图，不调用 Agent、工具、模型或数据源。"""
        decision = route_question(question)
        workflow = self._workflow_by_intent.get(decision.intent)
        if workflow is None:
            return ExecutionPlanPreview(
                route_intent=decision.intent,
                reason_code=decision.reason_code,
                workflow=None,
                execution_mode="existing_qa_core_handler",
                steps=(),
            )
        return ExecutionPlanPreview(
            route_intent=decision.intent,
            reason_code=decision.reason_code,
            workflow=workflow,
            execution_mode="fixed_graph_preview",
            steps=workflow.steps,
        )

    @staticmethod
    def _validate_agents(
        agents: tuple[AgentDefinition, ...],
    ) -> dict[str, AgentDefinition]:
        if not agents:
            raise ValueError("AGENT_REGISTRY_EMPTY")
        validated: dict[str, AgentDefinition] = {}
        for agent in agents:
            if not _KEY_PATTERN.fullmatch(agent.agent_key) or not _VERSION_PATTERN.fullmatch(
                agent.version
            ):
                raise ValueError("AGENT_DEFINITION_INVALID")
            if (
                not agent.display_name.strip()
                or not agent.description.strip()
                or agent.state is not DefinitionState.REGISTERED
                or not isinstance(agent.role, AgentRole)
                or not isinstance(agent.model_policy, ModelPolicy)
                or agent.domain not in DOMAIN_KEYS
            ):
                raise ValueError("AGENT_DEFINITION_INVALID")
            if agent.agent_key in validated:
                raise ValueError("AGENT_KEY_DUPLICATE")
            if agent.can_write:
                raise ValueError("AGENT_WRITE_PERMISSION_FORBIDDEN")
            if agent.can_delegate and agent.role is not AgentRole.COORDINATOR:
                raise ValueError("AGENT_DELEGATION_PERMISSION_FORBIDDEN")
            if len(agent.tool_names) != len(set(agent.tool_names)) or not set(
                agent.tool_names
            ).issubset(ALLOWED_READ_ONLY_TOOLS):
                raise ValueError("AGENT_TOOL_PERMISSION_INVALID")
            validate_skill_assignment(agent.agent_key, agent.skill_names)
            if agent.role is AgentRole.COMPOSER and agent.tool_names:
                raise ValueError("COMPOSER_TOOL_PERMISSION_FORBIDDEN")
            validated[agent.agent_key] = agent
        return validated

    def _validate_workflows(
        self, workflows: tuple[WorkflowDefinition, ...]
    ) -> dict[str, WorkflowDefinition]:
        if not workflows:
            raise ValueError("WORKFLOW_REGISTRY_EMPTY")
        validated: dict[str, WorkflowDefinition] = {}
        for workflow in workflows:
            if (
                not _KEY_PATTERN.fullmatch(workflow.workflow_key)
                or not _VERSION_PATTERN.fullmatch(workflow.version)
                or workflow.execution_mode != "fixed_graph"
                or not workflow.route_intents
                or not workflow.steps
                or workflow.state
                not in {
                    DefinitionState.DRAFT,
                    DefinitionState.REGISTERED,
                    DefinitionState.SUPERSEDED,
                }
                or not workflow.display_name.strip()
                or not workflow.description.strip()
                or any(not isinstance(intent, Intent) for intent in workflow.route_intents)
                or workflow.domain not in DOMAIN_KEYS
            ):
                raise ValueError("WORKFLOW_DEFINITION_INVALID")
            if workflow.workflow_key in validated:
                raise ValueError("WORKFLOW_KEY_DUPLICATE")
            step_by_key = self._validate_workflow_steps(workflow.steps)
            self._validate_dependency_graph(step_by_key)
            validated[workflow.workflow_key] = workflow
        return validated

    def _validate_workflow_steps(
        self, steps: tuple[WorkflowStepDefinition, ...]
    ) -> dict[str, WorkflowStepDefinition]:
        step_by_key: dict[str, WorkflowStepDefinition] = {}
        for step in steps:
            if (
                not _KEY_PATTERN.fullmatch(step.step_key)
                or step.agent_key not in self._agents
                or step.timeout_ms < 100
                or step.timeout_ms > 20_000
                or step.max_attempts < 1
                or step.max_attempts > 2
            ):
                raise ValueError("WORKFLOW_STEP_INVALID")
            if step.step_key in step_by_key:
                raise ValueError("WORKFLOW_STEP_DUPLICATE")
            if len(step.depends_on) != len(set(step.depends_on)):
                raise ValueError("WORKFLOW_DEPENDENCY_DUPLICATE")
            step_by_key[step.step_key] = step
        for step in steps:
            if any(dependency not in step_by_key for dependency in step.depends_on):
                raise ValueError("WORKFLOW_DEPENDENCY_UNKNOWN")
            if step.step_key in step.depends_on:
                raise ValueError("WORKFLOW_DEPENDENCY_CYCLE")
        return step_by_key

    @staticmethod
    def _validate_dependency_graph(
        step_by_key: dict[str, WorkflowStepDefinition],
    ) -> None:
        remaining = set(step_by_key)
        completed: set[str] = set()
        while remaining:
            ready = {
                step_key
                for step_key in remaining
                if set(step_by_key[step_key].depends_on).issubset(completed)
            }
            if not ready:
                raise ValueError("WORKFLOW_DEPENDENCY_CYCLE")
            completed.update(ready)
            remaining.difference_update(ready)

    @staticmethod
    def _index_workflows_by_intent(
        workflows: dict[str, WorkflowDefinition],
    ) -> dict[Intent, WorkflowDefinition]:
        workflow_by_intent: dict[Intent, WorkflowDefinition] = {}
        for workflow in workflows.values():
            for intent in workflow.route_intents:
                if intent in workflow_by_intent:
                    raise ValueError("WORKFLOW_INTENT_DUPLICATE")
                workflow_by_intent[intent] = workflow
        return workflow_by_intent


def _step(
    step_key: str,
    agent_key: str,
    *,
    depends_on: tuple[str, ...] = (),
    required: bool = True,
    timeout_ms: int = 3_000,
    max_attempts: int = 1,
) -> WorkflowStepDefinition:
    return WorkflowStepDefinition(
        step_key=step_key,
        agent_key=agent_key,
        depends_on=depends_on,
        required=required,
        timeout_ms=timeout_ms,
        max_attempts=max_attempts,
    )


def build_default_control_plane() -> LocalMultiAgentControlPlane:
    """构建当前已批准的十三 Agent、九固定图多业务域控制面。"""
    agents = (
        AgentDefinition(
            "coordinator",
            "协调器",
            "使用既有确定性路由选择固定执行图。",
            AgentRole.COORDINATOR,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_RETAIL_OPS,
            skill_names=skill_names_for("coordinator"),
            can_delegate=True,
        ),
        AgentDefinition(
            "product-evidence",
            "商品证据 Agent",
            "按商品或订单编号读取公开合成的只读事实与商品级经营快照。",
            AgentRole.EVIDENCE_SPECIALIST,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_RETAIL_OPS,
            tool_names=(
                "get_product",
                "list_inventory",
                "get_product_performance",
                "get_order_snapshot",
            ),
            skill_names=skill_names_for("product-evidence"),
        ),
        AgentDefinition(
            "metric-evidence",
            "指标证据 Agent",
            "通过白名单指标计划读取已发布结构化证据。",
            AgentRole.EVIDENCE_SPECIALIST,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_RETAIL_OPS,
            tool_names=("query_metric",),
            skill_names=skill_names_for("metric-evidence"),
        ),
        AgentDefinition(
            "knowledge-evidence",
            "知识证据 Agent",
            "仅检索已发布且已授权的知识库证据。",
            AgentRole.EVIDENCE_SPECIALIST,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_RETAIL_OPS,
            tool_names=("search_authorized_knowledge",),
            skill_names=skill_names_for("knowledge-evidence"),
        ),
        AgentDefinition(
            "evidence-guard",
            "证据守卫",
            "校验证据类型、版本和缺失原因，不补造事实。",
            AgentRole.GUARD,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_RETAIL_OPS,
            skill_names=skill_names_for("evidence-guard"),
        ),
        AgentDefinition(
            "explanation-composer",
            "解释组织 Agent",
            "可选地用已批准 Provider 组织已验证证据，不获得工具权限。",
            AgentRole.COMPOSER,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_RETAIL_OPS,
            skill_names=skill_names_for("explanation-composer"),
            model_policy=ModelPolicy.APPROVED_PROVIDER_OPTIONAL,
        ),
        AgentDefinition(
            "output-guard",
            "输出守卫",
            "检查来源、版本和降级合同并映射统一响应。",
            AgentRole.GUARD,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_RETAIL_OPS,
            skill_names=skill_names_for("output-guard"),
        ),
        # 阶段 14：多业务域证据 Agent（财务/销售 CRM/智能客服/数据分析）
        AgentDefinition(
            "finance-metric-evidence",
            "财务指标证据 Agent",
            "通过财务白名单指标读取已发布财务版本的报销金额。",
            AgentRole.EVIDENCE_SPECIALIST,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_FINANCE,
            tool_names=("query_finance_metric",),
            skill_names=skill_names_for("finance-metric-evidence"),
        ),
        AgentDefinition(
            "finance-evidence",
            "财务单据证据 Agent",
            "按报销单编号读取已发布财务版本的受控快照。",
            AgentRole.EVIDENCE_SPECIALIST,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_FINANCE,
            tool_names=("get_expense_snapshot",),
            skill_names=skill_names_for("finance-evidence"),
        ),
        AgentDefinition(
            "crm-metric-evidence",
            "CRM 指标证据 Agent",
            "通过 CRM 白名单指标读取已发布 CRM 版本的线索与商机金额。",
            AgentRole.EVIDENCE_SPECIALIST,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_SALES_CRM,
            tool_names=("query_crm_metric",),
            skill_names=skill_names_for("crm-metric-evidence"),
        ),
        AgentDefinition(
            "crm-evidence",
            "CRM 商机证据 Agent",
            "按商机编号读取已发布 CRM 版本的受控快照。",
            AgentRole.EVIDENCE_SPECIALIST,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_SALES_CRM,
            tool_names=("get_lead_snapshot",),
            skill_names=skill_names_for("crm-evidence"),
        ),
        AgentDefinition(
            "refund-evidence",
            "退款进度证据 Agent",
            "按退款单编号读取已发布客服版本的受控快照。",
            AgentRole.EVIDENCE_SPECIALIST,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_CUSTOMER_SERVICE,
            tool_names=("get_refund_snapshot",),
            skill_names=skill_names_for("refund-evidence"),
        ),
        AgentDefinition(
            "data-analysis-evidence",
            "数据分析证据 Agent",
            "通过零售白名单指标执行近 N 天趋势汇总。",
            AgentRole.EVIDENCE_SPECIALIST,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_DATA_ANALYSIS,
            tool_names=("query_metric",),
            skill_names=skill_names_for("data-analysis-evidence"),
        ),
    )
    workflows = (
        WorkflowDefinition(
            "structured-evidence",
            "结构化指标证据流",
            "协调器选择指标证据 Agent，并由输出守卫完成合同检查。",
            "v1",
            DefinitionState.DRAFT,
            (Intent.STRUCTURED_METRIC,),
            (
                _step("coordinate", "coordinator"),
                _step(
                    "fetch-metric",
                    "metric-evidence",
                    depends_on=("coordinate",),
                    max_attempts=2,
                ),
                _step("verify-output", "output-guard", depends_on=("fetch-metric",)),
            ),
        ),
        WorkflowDefinition(
            "knowledge-evidence",
            "授权知识证据流",
            "协调器选择知识证据 Agent，并由输出守卫完成合同检查。",
            "v1",
            DefinitionState.DRAFT,
            (Intent.RAG_DOCUMENT,),
            (
                _step("coordinate", "coordinator"),
                _step(
                    "fetch-knowledge",
                    "knowledge-evidence",
                    depends_on=("coordinate",),
                    max_attempts=2,
                ),
                _step("verify-output", "output-guard", depends_on=("fetch-knowledge",)),
            ),
        ),
        WorkflowDefinition(
            "mixed-evidence",
            "混合证据分析流",
            "并行取得指标和知识证据，经证据守卫后可选组织解释。",
            "v1",
            DefinitionState.DRAFT,
            (Intent.MIXED_ANALYSIS,),
            (
                _step("coordinate", "coordinator"),
                _step(
                    "fetch-metric",
                    "metric-evidence",
                    depends_on=("coordinate",),
                    max_attempts=2,
                ),
                _step(
                    "fetch-knowledge",
                    "knowledge-evidence",
                    depends_on=("coordinate",),
                    max_attempts=2,
                ),
                _step(
                    "verify-evidence",
                    "evidence-guard",
                    depends_on=("fetch-metric", "fetch-knowledge"),
                ),
                _step(
                    "compose-explanation",
                    "explanation-composer",
                    depends_on=("verify-evidence",),
                    required=False,
                    timeout_ms=12_000,
                ),
                _step(
                    "verify-output",
                    "output-guard",
                    depends_on=("compose-explanation",),
                ),
            ),
        ),
        # 阶段 14：多业务域固定图（全部以 draft 进入注册表，发布门禁保留）
        WorkflowDefinition(
            "finance-metric",
            "财务报销金额指标流",
            "协调器选择财务指标证据 Agent，并由输出守卫完成合同检查。",
            "v1",
            DefinitionState.DRAFT,
            (Intent.FINANCE_METRIC,),
            (
                _step("coordinate", "coordinator"),
                _step(
                    "fetch-metric",
                    "finance-metric-evidence",
                    depends_on=("coordinate",),
                    max_attempts=2,
                ),
                _step("verify-output", "output-guard", depends_on=("fetch-metric",)),
            ),
            domain=DOMAIN_FINANCE,
        ),
        WorkflowDefinition(
            "finance-expense-query",
            "财务报销单快照流",
            "按报销单编号读取受控快照，并由输出守卫完成合同检查。",
            "v1",
            DefinitionState.DRAFT,
            (Intent.EXPENSE_QUERY,),
            (
                _step("coordinate", "coordinator"),
                _step(
                    "fetch-expense",
                    "finance-evidence",
                    depends_on=("coordinate",),
                    max_attempts=2,
                ),
                _step("verify-output", "output-guard", depends_on=("fetch-expense",)),
            ),
            domain=DOMAIN_FINANCE,
        ),
        WorkflowDefinition(
            "crm-metric",
            "CRM 线索与商机指标流",
            "协调器选择 CRM 指标证据 Agent，并由输出守卫完成合同检查。",
            "v1",
            DefinitionState.DRAFT,
            (Intent.CRM_METRIC,),
            (
                _step("coordinate", "coordinator"),
                _step(
                    "fetch-metric",
                    "crm-metric-evidence",
                    depends_on=("coordinate",),
                    max_attempts=2,
                ),
                _step("verify-output", "output-guard", depends_on=("fetch-metric",)),
            ),
            domain=DOMAIN_SALES_CRM,
        ),
        WorkflowDefinition(
            "crm-lead-query",
            "CRM 商机快照流",
            "按商机编号读取受控快照，并由输出守卫完成合同检查。",
            "v1",
            DefinitionState.DRAFT,
            (Intent.LEAD_QUERY,),
            (
                _step("coordinate", "coordinator"),
                _step(
                    "fetch-lead",
                    "crm-evidence",
                    depends_on=("coordinate",),
                    max_attempts=2,
                ),
                _step("verify-output", "output-guard", depends_on=("fetch-lead",)),
            ),
            domain=DOMAIN_SALES_CRM,
        ),
        WorkflowDefinition(
            "refund-progress-query",
            "退款进度快照流",
            "按退款单编号读取受控快照，并由输出守卫完成合同检查。",
            "v1",
            DefinitionState.DRAFT,
            (Intent.REFUND_QUERY,),
            (
                _step("coordinate", "coordinator"),
                _step(
                    "fetch-refund",
                    "refund-evidence",
                    depends_on=("coordinate",),
                    max_attempts=2,
                ),
                _step("verify-output", "output-guard", depends_on=("fetch-refund",)),
            ),
            domain=DOMAIN_CUSTOMER_SERVICE,
        ),
        WorkflowDefinition(
            "trend-evidence",
            "近 N 天趋势证据流",
            "按零售白名单指标输出逐日趋势与首末变化，由输出守卫检查。",
            "v1",
            DefinitionState.DRAFT,
            (Intent.TREND_METRIC,),
            (
                _step("coordinate", "coordinator"),
                _step(
                    "fetch-trend",
                    "data-analysis-evidence",
                    depends_on=("coordinate",),
                    max_attempts=2,
                ),
                _step("verify-output", "output-guard", depends_on=("fetch-trend",)),
            ),
            domain=DOMAIN_DATA_ANALYSIS,
        ),
    )
    plane = LocalMultiAgentControlPlane(agents=agents, workflows=workflows)
    status = plane.platform_status()
    actual_counts = {
        "agents": status["registered_agent_count"],
        "workflows": status["registered_workflow_count"],
        "skills": status["registered_skill_count"],
        "tools": status["registered_tool_count"],
    }
    if actual_counts != EXPECTED_REGISTRY_COUNTS:
        raise RuntimeError("DEFAULT_REGISTRY_COUNT_DRIFT")
    return plane
