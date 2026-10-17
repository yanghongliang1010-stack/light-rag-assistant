# =============================================================================
# QA Core 模块说明：backend/app/agent_skill_registry.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""每个本地 Agent 的可审查 Skill 绑定与文件完整性校验。"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Iterable

SKILLS_ROOT = Path(__file__).resolve().parents[1] / "agent_skills"
AGENT_SKILL_ASSIGNMENTS: dict[str, tuple[str, str]] = {
    "coordinator": ("route-selection", "delegation-budget"),
    "product-evidence": ("product-fact-boundary", "product-performance-scope"),
    "metric-evidence": ("metric-allowlist", "metric-date-scope"),
    "knowledge-evidence": ("authorized-retrieval", "source-citation"),
    "evidence-guard": ("evidence-completeness", "evidence-conflict"),
    "explanation-composer": ("evidence-only-composition", "approved-model-boundary"),
    "output-guard": ("output-contract", "safe-refusal"),
    "finance-metric-evidence": ("finance-metric-allowlist", "finance-date-currency"),
    "finance-evidence": ("expense-snapshot-fields", "expense-missing-data"),
    "crm-metric-evidence": ("crm-metric-allowlist", "crm-period-evidence"),
    "crm-evidence": ("lead-snapshot-fields", "lead-missing-record"),
    "refund-evidence": ("refund-snapshot-fields", "refund-aggregation-refusal"),
    "data-analysis-evidence": ("trend-window-limit", "trend-source-evidence"),
}

# 每条 Skill 必须保留的运行时安全不变量。它们不是自由 Prompt：策略编译时
# 只接受明确的、可测试的约束短语；缺失则该 Agent 不能进入受控运行时。
_CRITICAL_RULE_PHRASES: dict[str, str] = {
    "route-selection": "只使用已有确定性路由",
    "delegation-budget": "不递归委派",
    "product-fact-boundary": "只调用 `get_product`",
    "product-performance-scope": "固定读取 `get_product` 与 `get_product_performance`",
    "metric-allowlist": "只调用 `query_metric`",
    "metric-date-scope": "保留数据版本、日期范围与口径",
    "authorized-retrieval": "只调用 `search_authorized_knowledge`",
    "source-citation": "输出只引用工具返回的资料名称、版本和命中证据",
    "evidence-completeness": "缺少任一必需证据时停止组织结论",
    "evidence-conflict": "标记冲突并停止输出结论",
    "evidence-only-composition": "只改写已验证的数字、来源、版本和缺失说明",
    "approved-model-boundary": "未获批准或模型不可用时不调用模型",
    "output-contract": "输出必须保留可用的数据或知识版本、来源和运行模式",
    "safe-refusal": "而不是编造答案",
    "finance-metric-allowlist": "只调用 `query_finance_metric`",
    "finance-date-currency": "只使用工具返回的业务日期、币种和已发布版本",
    "expense-snapshot-fields": "只调用 `get_expense_snapshot`",
    "expense-missing-data": "只把快照存在的字段作为事实",
    "crm-metric-allowlist": "只调用 `query_crm_metric`",
    "crm-period-evidence": "输出必须包含工具返回的日期范围与版本凭证",
    "lead-snapshot-fields": "只调用 `get_lead_snapshot`",
    "lead-missing-record": "返回稳定缺失原因",
    "refund-snapshot-fields": "只调用 `get_refund_snapshot`",
    "refund-aggregation-refusal": "当前只支持退款单进度快照",
    "trend-window-limit": "N 不超过 31 天",
    "trend-source-evidence": "保留数据版本、日期覆盖和登记指标名",
}


@dataclass(frozen=True)
class AgentSkillDetail:
    """供管理员 Studio 展示的可维护 Skill 摘要。"""

    name: str
    title: str
    description: str
    source_path: str
    revision: str


@dataclass(frozen=True)
class AgentSkillRuntimeRule:
    """从仓库 Skill 编译出的受限运行时规则，不包含任意 Markdown 正文。"""

    revision: str
    rule: str


def skill_names_for(agent_key: str) -> tuple[str, str]:
    """返回固定 Agent 的两项职责 Skill；未知 Agent 必须显式新增合同。"""
    try:
        return AGENT_SKILL_ASSIGNMENTS[agent_key]
    except KeyError as error:
        raise ValueError("AGENT_SKILL_ASSIGNMENT_MISSING") from error


def skill_details_for(agent_key: str) -> tuple[AgentSkillDetail, ...]:
    """读取固定 Skill 的标题、摘要和仓库内相对路径，供已认证 Studio 使用。"""
    return tuple(
        _skill_detail(agent_key, skill_name)
        for skill_name in AGENT_SKILL_ASSIGNMENTS.get(agent_key, ())
    )


def validate_skill_assignment(agent_key: str, skill_names: tuple[str, ...]) -> None:
    """确保绑定没有漂移，且每项 Skill 文档实际存在。"""
    expected = AGENT_SKILL_ASSIGNMENTS.get(agent_key)
    if expected is None:
        if skill_names:
            raise ValueError("AGENT_SKILL_ASSIGNMENT_INVALID")
        return
    if skill_names != expected or not 2 <= len(skill_names) <= 3:
        raise ValueError("AGENT_SKILL_ASSIGNMENT_INVALID")
    for skill_name in skill_names:
        _skill_detail(agent_key, skill_name)


def skill_runtime_rules_for(
    agent_key: str, skill_names: Iterable[str] | None = None
) -> tuple[AgentSkillRuntimeRule, ...]:
    """把职责 Skill 的首批规则编译为 sidecar 可用的安全摘要。

    不使用展示缓存：管理员在受控草稿中修改的文件需要由下一次策略解析重新读取。
    规则只取每份文档开头的三条 ``-`` 条目、逐条限长，避免 Skill 变成可注入的自由 Prompt。
    """
    names = (
        tuple(skill_names)
        if skill_names is not None
        else AGENT_SKILL_ASSIGNMENTS.get(agent_key, ())
    )
    compiled: list[AgentSkillRuntimeRule] = []
    for skill_name in names:
        content = _read_skill_content(agent_key, skill_name)
        detail = _parse_skill_detail(agent_key, skill_name, content)
        bullets = [
            line.removeprefix("- ").strip()
            for line in content.splitlines()
            if line.startswith("- ") and line.removeprefix("- ").strip()
        ][:3]
        if not bullets:
            raise ValueError("AGENT_SKILL_DOCUMENT_INVALID")
        for bullet in bullets:
            if len(bullet) > 280 or "\x00" in bullet:
                raise ValueError("AGENT_SKILL_RUNTIME_RULE_INVALID")
        compiled.append(
            AgentSkillRuntimeRule(
                revision=detail.revision,
                rule=f"[{skill_name}] " + "；".join(bullets),
            )
        )
    rules = tuple(compiled)
    if len("\n".join(item.rule for item in rules)) > 2_000:
        raise ValueError("AGENT_SKILL_RUNTIME_RULE_INVALID")
    if not runtime_rules_enforceable(agent_key, rules):
        raise ValueError("AGENT_SKILL_RUNTIME_RULE_UNENFORCEABLE")
    return rules


def runtime_rules_enforceable(
    agent_key: str,
    rules: Iterable[AgentSkillRuntimeRule],
) -> bool:
    """验证已编译 Skill 能否在运行时作为受限 Guardrail 使用。

    返回 ``False`` 时调用方必须停止受控 Agent 路径，不能把失效文档当作仅
    Studio 展示的说明。Tool 权限不从此处派生，仍只能来自 Agent 策略。
    """
    expected_names = AGENT_SKILL_ASSIGNMENTS.get(agent_key)
    actual_rules = tuple(rules)
    if expected_names is None or len(actual_rules) != len(expected_names):
        return False
    for skill_name, runtime_rule in zip(expected_names, actual_rules, strict=True):
        required_phrase = _CRITICAL_RULE_PHRASES.get(skill_name)
        if (
            required_phrase is None
            or len(runtime_rule.revision) != 12
            or not runtime_rule.rule.startswith(f"[{skill_name}] ")
            or required_phrase not in runtime_rule.rule
        ):
            return False
    return True


@lru_cache(maxsize=32)
def _skill_detail(agent_key: str, skill_name: str) -> AgentSkillDetail:
    return _parse_skill_detail(agent_key, skill_name, _read_skill_content(agent_key, skill_name))


def _read_skill_content(agent_key: str, skill_name: str) -> str:
    # 原运行规则文件为 SKILL.md；发布仓库仅保留 README.md。
    # document = SKILLS_ROOT / agent_key / skill_name / "SKILL.md"
    document = SKILLS_ROOT / agent_key / skill_name / "SKILL.rule"
    try:
        return document.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise ValueError("AGENT_SKILL_DOCUMENT_MISSING") from error


def _parse_skill_detail(agent_key: str, skill_name: str, content: str) -> AgentSkillDetail:
    # 原运行规则文件为 SKILL.md；发布仓库仅保留 README.md。
    # document = SKILLS_ROOT / agent_key / skill_name / "SKILL.md"
    document = SKILLS_ROOT / agent_key / skill_name / "SKILL.rule"
    lines = content.splitlines()
    trigger_description = next(
        (
            line.removeprefix("description:").strip()
            for line in lines
            if line.startswith("description:")
        ),
        "",
    )
    title = next((line.removeprefix("# ").strip() for line in lines if line.startswith("# ")), "")
    responsibility = next(
        (line.removeprefix("- ").strip() for line in lines if line.startswith("- ")),
        "",
    )
    declared_name = next(
        (line.removeprefix("name:").strip() for line in lines if line.startswith("name:")),
        "",
    )
    if (
        declared_name != f"{agent_key}-{skill_name}"
        or not trigger_description
        or not title
        or not responsibility
    ):
        raise ValueError("AGENT_SKILL_DOCUMENT_INVALID")
    return AgentSkillDetail(
        name=skill_name,
        title=title,
        description=responsibility,
        source_path=document.relative_to(SKILLS_ROOT.parent).as_posix(),
        revision=sha256(content.encode("utf-8")).hexdigest()[:12],
    )
