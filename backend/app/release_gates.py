# =============================================================================
# QA Core 模块说明：backend/app/release_gates.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""发布候选的受控门禁评估。

门禁只读取公开合成评测聚合、注册表和 Tool 合同；不执行模型、不读取业务事实，
也不把问题、答案、Prompt 或工具参数写入候选元数据。
"""

from __future__ import annotations

import json
from hashlib import sha256
from typing import Mapping

from app.agent_eval import EVAL_CASES, load_baseline
from app.agent_execution_policy import _REQUIRED_TOOLS, AgentExecutionPolicyResolver
from app.multi_agent_control_plane import ALLOWED_READ_ONLY_TOOLS, LocalMultiAgentControlPlane
from app.tool_registry import ToolAccessContext, ToolRegistry

RELEASE_GATE_CONTRACT = "agent-release-gates-v1"
_QUALITY_FIELDS = ("route_accuracy", "tool_success_rate", "evidence_completeness")


class ReleaseGateEvaluationError(RuntimeError):
    """候选不能产生安全、可比较门禁摘要时拒绝继续。"""


def evaluation_snapshot_ref(baseline: Mapping[str, object]) -> str:
    """生成不含时间戳、问题或答案的稳定评测快照引用。"""
    pieces = [
        str(baseline.get("contract_version", "")),
        str(baseline.get("case_count", "")),
        *(str(baseline.get(name, "")) for name in _QUALITY_FIELDS),
        str(bool(baseline.get("model_called"))),
        str(baseline.get("estimated_cost_usd", "")),
        ",".join(sorted(str(item) for item in (baseline.get("failed_shapes") or []))),
    ]
    return f"eval-{sha256('|'.join(pieces).encode('utf-8')).hexdigest()[:16]}"


def load_evaluation_snapshot() -> tuple[dict[str, object], str]:
    baseline = load_baseline()
    if not isinstance(baseline, dict):
        raise ReleaseGateEvaluationError("RELEASE_EVALUATION_BASELINE_MISSING")
    return baseline, evaluation_snapshot_ref(baseline)


def baseline_quality_summary(
    baseline: Mapping[str, object], baseline_ref: str
) -> dict[str, object]:
    """提供首次稳定基线可保存的扁平聚合字段。"""
    return {
        "evaluation_ref": baseline_ref,
        "case_count": _as_int(baseline.get("case_count")),
        "route_accuracy": _as_fraction(baseline.get("route_accuracy")),
        "tool_success_rate": _as_fraction(baseline.get("tool_success_rate")),
        "evidence_completeness": _as_fraction(baseline.get("evidence_completeness")),
        "model_called": baseline.get("model_called") is True,
        "estimated_cost_usd": _as_number(baseline.get("estimated_cost_usd")),
        "failed_shape_count": len(baseline.get("failed_shapes") or []),
    }


class ReleaseGateEvaluator:
    """将 G1-G4 评估为可持久化的扁平聚合，不接受浏览器提交的通过结果。"""

    def __init__(
        self, *, control_plane: LocalMultiAgentControlPlane, tool_registry: ToolRegistry
    ) -> None:
        self._control_plane = control_plane
        self._tool_registry = tool_registry

    def evaluate(
        self, *, stable_summary: Mapping[str, object] | None = None
    ) -> tuple[tuple[str, bool, dict[str, object]], ...]:
        baseline, baseline_ref = load_evaluation_snapshot()
        g1_passed, g1_summary = self._agent_evaluation(baseline, baseline_ref)
        g2_passed, g2_summary = self._tool_permissions()
        g3_passed, g3_summary = self._security_contract()
        g4_passed, g4_summary = self._regression(
            baseline=baseline,
            baseline_ref=baseline_ref,
            stable_summary=stable_summary,
        )
        return (
            ("agent_evaluation", g1_passed, g1_summary),
            ("tool_permission", g2_passed, g2_summary),
            ("security", g3_passed, g3_summary),
            ("regression", g4_passed, g4_summary),
        )

    def reviewed_contract_ref(self, *, evaluation_ref: str | None = None) -> str:
        """为候选锁定可执行控制面与评测快照，而不是只锁工作流描述。

        内容只含版本、白名单、Schema 和已编译的策略摘要；不含问题、答案、
        Prompt、工具参数或业务数据。任何 Agent/Skill/Tool/策略/评测快照变化
        都会生成新引用，使已有批准不能继续灰度或提升。
        """
        if evaluation_ref is None:
            _, evaluation_ref = load_evaluation_snapshot()
        resolver = AgentExecutionPolicyResolver(self._control_plane)
        agents = [
            {
                "key": agent.agent_key,
                "version": agent.version,
                "state": agent.state.value,
                "tools": sorted(agent.tool_names),
                "skills": sorted(agent.skill_names),
                "model_policy": agent.model_policy.value,
                "can_delegate": agent.can_delegate,
                "can_write": agent.can_write,
            }
            for agent in sorted(self._control_plane.list_agents(), key=lambda item: item.agent_key)
        ]
        workflows = [
            {
                "key": workflow.workflow_key,
                "version": workflow.version,
                "state": workflow.state.value,
                "intents": sorted(intent.value for intent in workflow.route_intents),
                "steps": [
                    {
                        "key": step.step_key,
                        "agent": step.agent_key,
                        "depends_on": sorted(step.depends_on),
                        "required": step.required,
                        "timeout_ms": step.timeout_ms,
                        "max_attempts": step.max_attempts,
                    }
                    for step in workflow.steps
                ],
            }
            for workflow in sorted(
                self._control_plane.list_workflows(),
                key=lambda item: (item.workflow_key, item.version),
            )
        ]
        policies = []
        for intent in sorted(_REQUIRED_TOOLS, key=lambda item: item.value):
            policy = resolver.resolve_for_intent(intent)
            policies.append(
                {
                    "intent": intent.value,
                    "agent": policy.agent_key,
                    "tools": sorted(policy.allowed_tool_names),
                    "policy_ref": policy.policy_ref,
                    "skill_revisions": list(policy.skill_revisions),
                    "rules": [rule.rule for rule in policy.runtime_rules],
                }
            )
        tools = [
            {
                "name": contract["name"],
                "required_role": contract["required_role"],
                "read_only": contract["read_only"],
                "input_schema": contract["input_schema"],
            }
            for contract in sorted(
                self._tool_registry.list_contracts(), key=lambda item: str(item["name"])
            )
        ]
        payload = {
            "contract": RELEASE_GATE_CONTRACT,
            "evaluation_ref": evaluation_ref,
            "agents": agents,
            "workflows": workflows,
            "policies": policies,
            "tools": tools,
        }
        encoded = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        return f"reviewed-{sha256(encoded.encode('utf-8')).hexdigest()[:24]}"

    @staticmethod
    def _agent_evaluation(
        baseline: Mapping[str, object], baseline_ref: str
    ) -> tuple[bool, dict[str, object]]:
        case_count = _as_int(baseline.get("case_count"))
        route_accuracy = _as_fraction(baseline.get("route_accuracy"))
        tool_success_rate = _as_fraction(baseline.get("tool_success_rate"))
        evidence_completeness = _as_fraction(baseline.get("evidence_completeness"))
        model_called = baseline.get("model_called") is True
        estimated_cost = _as_number(baseline.get("estimated_cost_usd"))
        failed_count = len(baseline.get("failed_shapes") or [])
        passed = (
            case_count >= len(EVAL_CASES)
            and route_accuracy == 1.0
            and tool_success_rate == 1.0
            and evidence_completeness == 1.0
            and not model_called
            and estimated_cost == 0.0
            and failed_count == 0
        )
        return passed, {
            "contract": RELEASE_GATE_CONTRACT,
            **baseline_quality_summary(baseline, baseline_ref),
        }

    def _tool_permissions(self) -> tuple[bool, dict[str, object]]:
        contracts = self._tool_registry.list_contracts()
        contract_names = {str(item["name"]) for item in contracts}
        all_read_only = all(item.get("read_only") is True for item in contracts)
        assigned_tools = {
            tool_name
            for agent in self._control_plane.list_agents()
            for tool_name in agent.tool_names
        }
        resolver = AgentExecutionPolicyResolver(self._control_plane)
        policy_tool_coverage = True
        for intent, required_tools in _REQUIRED_TOOLS.items():
            try:
                policy = resolver.resolve_for_intent(intent)
            except Exception:
                policy_tool_coverage = False
                break
            if policy.allowed_tool_names != required_tools or not required_tools.issubset(
                contract_names
            ):
                policy_tool_coverage = False
                break
        denied = self._tool_registry.execute(
            "get_product",
            {"product_id": "P1001"},
            context=ToolAccessContext(actor_role="owner", require_agent_policy=True),
        )
        policy_required = denied.error_code == "TOOL_POLICY_REQUIRED"
        passed = (
            contract_names == set(ALLOWED_READ_ONLY_TOOLS)
            and all_read_only
            and contract_names.issubset(assigned_tools)
            and policy_tool_coverage
            and policy_required
        )
        return passed, {
            "registered_tool_count": len(contract_names),
            "agent_tool_coverage": len(contract_names & assigned_tools),
            "all_read_only": all_read_only,
            "policy_tool_coverage": policy_tool_coverage,
            "policy_required_rejected": policy_required,
        }

    def _security_contract(self) -> tuple[bool, dict[str, object]]:
        contracts = self._tool_registry.list_contracts()
        extra_forbid = all(
            getattr(self._tool_registry.get(str(contract["name"])), "input_model").model_config.get(
                "extra"
            )
            == "forbid"
            for contract in contracts
        )
        no_write_agent = all(not agent.can_write for agent in self._control_plane.list_agents())
        no_write_tool = all(contract.get("read_only") is True for contract in contracts)
        passed = extra_forbid and no_write_agent and no_write_tool
        return passed, {
            "tool_input_extra_forbid": extra_forbid,
            "agent_write_forbidden": no_write_agent,
            "tool_write_forbidden": no_write_tool,
            "security_contract": RELEASE_GATE_CONTRACT,
        }

    @staticmethod
    def _regression(
        *,
        baseline: Mapping[str, object],
        baseline_ref: str,
        stable_summary: Mapping[str, object] | None,
    ) -> tuple[bool, dict[str, object]]:
        if not stable_summary:
            return False, {
                "stable_baseline_present": False,
                "evaluation_ref": baseline_ref,
                "regression_allowed": False,
            }
        current = {name: _as_fraction(baseline.get(name)) for name in _QUALITY_FIELDS}
        previous = {name: _as_fraction(stable_summary.get(name)) for name in _QUALITY_FIELDS}
        passed = all(current[name] >= previous[name] for name in _QUALITY_FIELDS)
        return passed, {
            "stable_baseline_present": True,
            "evaluation_ref": baseline_ref,
            "route_accuracy": current["route_accuracy"],
            "tool_success_rate": current["tool_success_rate"],
            "evidence_completeness": current["evidence_completeness"],
            "route_accuracy_delta": round(
                current["route_accuracy"] - previous["route_accuracy"], 6
            ),
            "tool_success_rate_delta": round(
                current["tool_success_rate"] - previous["tool_success_rate"], 6
            ),
            "evidence_completeness_delta": round(
                current["evidence_completeness"] - previous["evidence_completeness"], 6
            ),
            "regression_allowed": passed,
        }


def _as_fraction(value: object) -> float:
    number = _as_number(value)
    return number if 0.0 <= number <= 1.0 else -1.0


def _as_number(value: object) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else -1.0


def _as_int(value: object) -> int:
    return int(value) if isinstance(value, int) and not isinstance(value, bool) else -1
