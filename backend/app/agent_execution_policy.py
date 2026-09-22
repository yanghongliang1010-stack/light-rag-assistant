# =============================================================================
# QA Core 模块说明：backend/app/agent_execution_policy.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""一次运行的最小权限 Agent 策略。

策略由已加载的控制面定义编译，而不是由模型、浏览器或 Pi Extension 声明。
它既为 ToolRegistry 提供执行前白名单，也为 Pi sidecar 提供只读的职责规则摘要。
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256

from app.agent_skill_registry import AgentSkillRuntimeRule, skill_runtime_rules_for
from app.multi_agent_control_plane import (
    AgentDefinition,
    DefinitionState,
    LocalMultiAgentControlPlane,
)
from app.routing import Intent
from app.tool_registry import ToolAccessContext


class AgentExecutionPolicyError(ValueError):
    """没有满足最小权限要求的已登记 Agent 时拒绝执行。"""


@dataclass(frozen=True)
class AgentExecutionPolicy:
    """不包含问题、业务事实或密钥的单次执行策略。"""

    agent_key: str
    agent_version: str
    workflow_key: str
    workflow_version: str
    route_intent: Intent
    allowed_tool_names: frozenset[str]
    skill_revisions: tuple[str, ...]
    runtime_rules: tuple[AgentSkillRuntimeRule, ...]
    policy_ref: str

    def tool_context(self) -> ToolAccessContext:
        """生成 Registry 执行前必须验证的最小权限上下文。"""
        return ToolAccessContext(
            actor_role="owner",
            read_only=True,
            agent_key=self.agent_key,
            allowed_tool_names=self.allowed_tool_names,
            policy_ref=self.policy_ref,
            require_agent_policy=True,
        )

    def runtime_instruction(self) -> str:
        """供已受控 sidecar 使用的短规则，不包含用户输入。"""
        rules = "\n".join(item.rule for item in self.runtime_rules)
        return (
            f"当前调用 Agent：{self.agent_key}@{self.agent_version}。"
            f"当前允许工具：{', '.join(sorted(self.allowed_tool_names)) or '无'}。\n{rules}"
        ).strip()


_INTENT_AGENT_KEYS: dict[Intent, str] = {
    Intent.PRODUCT_QUERY: "product-evidence",
    Intent.INVENTORY_QUERY: "product-evidence",
    Intent.PRODUCT_ANALYSIS: "product-evidence",
    Intent.ORDER_QUERY: "product-evidence",
    Intent.STRUCTURED_METRIC: "metric-evidence",
    Intent.RAG_DOCUMENT: "knowledge-evidence",
    Intent.FINANCE_METRIC: "finance-metric-evidence",
    Intent.EXPENSE_QUERY: "finance-evidence",
    Intent.CRM_METRIC: "crm-metric-evidence",
    Intent.LEAD_QUERY: "crm-evidence",
    Intent.REFUND_QUERY: "refund-evidence",
    Intent.TREND_METRIC: "data-analysis-evidence",
}

_REQUIRED_TOOLS: dict[Intent, frozenset[str]] = {
    Intent.PRODUCT_QUERY: frozenset({"get_product"}),
    Intent.INVENTORY_QUERY: frozenset({"list_inventory"}),
    Intent.PRODUCT_ANALYSIS: frozenset({"get_product", "get_product_performance"}),
    Intent.ORDER_QUERY: frozenset({"get_order_snapshot"}),
    Intent.STRUCTURED_METRIC: frozenset({"query_metric"}),
    Intent.RAG_DOCUMENT: frozenset({"search_authorized_knowledge"}),
    Intent.FINANCE_METRIC: frozenset({"query_finance_metric"}),
    Intent.EXPENSE_QUERY: frozenset({"get_expense_snapshot"}),
    Intent.CRM_METRIC: frozenset({"query_crm_metric"}),
    Intent.LEAD_QUERY: frozenset({"get_lead_snapshot"}),
    Intent.REFUND_QUERY: frozenset({"get_refund_snapshot"}),
    Intent.TREND_METRIC: frozenset({"query_metric"}),
}


class AgentExecutionPolicyResolver:
    """从受控注册表解析意图/Agent 到不可扩权的运行策略。"""

    def __init__(self, control_plane: LocalMultiAgentControlPlane) -> None:
        self._control_plane = control_plane

    def resolve_for_intent(self, intent: Intent) -> AgentExecutionPolicy:
        agent_key = _INTENT_AGENT_KEYS.get(intent, "coordinator")
        required = _REQUIRED_TOOLS.get(intent, frozenset())
        return self.resolve_for_agent(agent_key, intent=intent, required_tools=required)

    def resolve_for_agent(
        self,
        agent_key: str,
        *,
        intent: Intent,
        required_tools: frozenset[str] | tuple[str, ...] = (),
    ) -> AgentExecutionPolicy:
        agent = self._agent(agent_key)
        required = frozenset(required_tools)
        capability_tools = frozenset(agent.tool_names)
        if not required.issubset(capability_tools):
            raise AgentExecutionPolicyError("AGENT_POLICY_TOOL_ASSIGNMENT_INVALID")
        # Agent 注册表声明长期能力；单次策略只放行当前意图确实需要的最小工具集。
        # 因此同一 Agent 同时拥有商品与订单能力时，订单回合不能顺手调用商品工具。
        allowed = required
        workflow = self._workflow_for(intent)
        try:
            skill_rules = skill_runtime_rules_for(agent.agent_key, agent.skill_names)
        except ValueError as error:
            raise AgentExecutionPolicyError("AGENT_SKILL_RUNTIME_RULE_INVALID") from error
        revisions = tuple(rule.revision for rule in skill_rules)
        fingerprint = "|".join(
            (
                agent.agent_key,
                agent.version,
                workflow[0],
                workflow[1],
                intent.value,
                ",".join(sorted(allowed)),
                ",".join(revisions),
            )
        )
        return AgentExecutionPolicy(
            agent_key=agent.agent_key,
            agent_version=agent.version,
            workflow_key=workflow[0],
            workflow_version=workflow[1],
            route_intent=intent,
            allowed_tool_names=allowed,
            skill_revisions=revisions,
            runtime_rules=skill_rules,
            policy_ref=sha256(fingerprint.encode("utf-8")).hexdigest()[:16],
        )

    def _agent(self, agent_key: str) -> AgentDefinition:
        for candidate in self._control_plane.list_agents():
            if candidate.agent_key == agent_key and candidate.state is DefinitionState.REGISTERED:
                return candidate
        raise AgentExecutionPolicyError("AGENT_POLICY_AGENT_NOT_REGISTERED")

    def _workflow_for(self, intent: Intent) -> tuple[str, str]:
        for workflow in self._control_plane.list_workflows():
            if intent in workflow.route_intents and workflow.state is DefinitionState.REGISTERED:
                return (workflow.workflow_key, workflow.version)
        return ("supervisor-delegation", "v1")
