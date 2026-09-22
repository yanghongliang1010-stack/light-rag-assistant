# =============================================================================
# QA Core 模块说明：backend/app/agent_eval.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""多 Agent 合成评测集与基线：路由准确率、工具成功率、证据完整率、成本与延迟。

评测集全部使用手工构造的公开合成问题，不读取真实业务数据。每个问题声明
期望路由意图与期望结论形态（结构化证据 / 授权来源 / 本地双证据 / 稳定拒答）。
执行器对每个问题运行固定图引擎并记录步骤；结果聚合为安全基线指标，可写入
固定 JSON 结果文件供 Studio 与文档引用。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from app.multi_agent_engine import ExecutionOutcome

EVAL_CONTRACT_VERSION = "multi-agent-eval-synthetic-v1"
EVAL_RESULT_PATH = Path("benchmarks/results/agent_eval_baseline_latest.json")


@dataclass(frozen=True)
class EvalCase:
    question: str
    expected_intent: str
    expected_shape: str  # structured | rag_source | mixed_local | refused | fact | trend


EVAL_CASES: tuple[EvalCase, ...] = (
    EvalCase(
        "比较 2026-01-14 与 2026-01-15 的销售额",
        "structured_metric",
        "structured",
    ),
    EvalCase(
        "比较 2026-01-14 与 2026-01-15 的销量",
        "structured_metric",
        "structured",
    ),
    EvalCase(
        "比较 2026-01-14 与 2026-01-15 的记录利润",
        "structured_metric",
        "structured",
    ),
    EvalCase(
        "售后政策是什么？",
        "rag_document",
        "rag_source",
    ),
    EvalCase(
        "运营复盘流程怎么执行？",
        "rag_document",
        "rag_source",
    ),
    EvalCase(
        "分析 2026-01-14 的销售额并参考售后政策",
        "mixed_analysis",
        "mixed_local",
    ),
    EvalCase(
        "分析 2026-01-14 的销售额并参考发货规则",
        "mixed_analysis",
        "refused",
    ),
    # 阶段 14：多业务域评测（财务/销售 CRM/智能客服/数据分析）
    EvalCase(
        "截至 2026-01-15 近2天销售额趋势",
        "trend_metric",
        "trend",
    ),
    EvalCase(
        "2026-01-15 的报销金额",
        "finance_metric",
        "structured",
    ),
    EvalCase(
        "2026-01-15 的商机金额",
        "crm_metric",
        "structured",
    ),
    EvalCase(
        "报销单 EXP-10001 的审批进度",
        "expense_query",
        "fact",
    ),
    EvalCase(
        "商机 LEAD-10001 现在是什么状态",
        "lead_query",
        "fact",
    ),
    EvalCase(
        "退款单 RFD-10001 的进度",
        "refund_query",
        "fact",
    ),
    EvalCase(
        "报销制度是什么？",
        "rag_document",
        "rag_source",
    ),
)


def assert_eval_cases() -> None:
    """评测集约束：非空、题目唯一、覆盖全部证据形态、拒答与五域意图。"""
    if not EVAL_CASES:
        raise AssertionError("EVAL_CASES_EMPTY")
    questions = [case.question for case in EVAL_CASES]
    if len(questions) != len(set(questions)):
        raise AssertionError("EVAL_CASE_DUPLICATE")
    shapes = {case.expected_shape for case in EVAL_CASES}
    intents = {case.expected_intent for case in EVAL_CASES}
    if not {"structured", "rag_source", "mixed_local", "refused", "fact", "trend"}.issubset(shapes):
        raise AssertionError("EVAL_SHAPES_INCOMPLETE")
    if not {
        "structured_metric",
        "rag_document",
        "mixed_analysis",
        "finance_metric",
        "crm_metric",
        "trend_metric",
        "expense_query",
        "lead_query",
        "refund_query",
    }.issubset(intents):
        raise AssertionError("EVAL_INTENTS_INCOMPLETE")


def evaluate_case(outcome: ExecutionOutcome | None, expected: EvalCase) -> dict:
    """按期望形态判定单题通过与否（结果缺失视为失败）。"""
    if outcome is None:
        return {"question_ok": False, "reason": "NO_OUTCOME"}
    result = outcome.result
    if expected.expected_shape == "structured":
        ok = result.answer_mode == "controlled_metric" and result.metric_evidence is not None
    elif expected.expected_shape == "rag_source":
        ok = result.answer_mode == "authorized_rag" and bool(result.sources)
    elif expected.expected_shape == "mixed_local":
        ok = result.answer_mode == "mixed_evidence_only" and result.metric_evidence is not None
    elif expected.expected_shape == "trend":
        ok = result.answer_mode == "controlled_trend" and result.metric_evidence is not None
    elif expected.expected_shape == "fact":
        ok = result.answer_mode == "controlled_fact"
    else:  # refused
        ok = result.answer_mode == "evidence_unavailable" and result.degraded_reason is not None
    return {
        "question_ok": ok,
        "answer_mode": result.answer_mode,
        "reason": result.degraded_reason,
    }


def aggregate(results: list[dict], *, model_called: bool = False) -> dict:
    """把逐题结果聚合为安全基线指标（不包含问题与答案）。"""
    total = len(results)
    passed = sum(1 for item in results if item.get("question_ok"))
    failed_steps = sum(
        1
        for item in results
        if item.get("expected_shape") != "refused"
        if isinstance(item.get("steps"), list)
        for step in item["steps"]
        if step.get("status") == "failed"
    )
    total_steps = sum(
        len(item.get("steps") or [])
        for item in results
        if item.get("expected_shape") != "refused" and isinstance(item.get("steps"), list)
    )
    tool_success_rate = (total_steps - failed_steps) / total_steps if total_steps else 1.0
    return {
        "contract_version": EVAL_CONTRACT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(),
        "case_count": total,
        "route_accuracy": passed / total if total else 0.0,
        "tool_success_rate": tool_success_rate,
        "evidence_completeness": passed / total if total else 0.0,
        "model_called": model_called,
        "estimated_cost_usd": 0.0,
        "total_elapsed_ms": sum(int(item.get("elapsed_ms") or 0) for item in results),
        "failed_shapes": sorted(
            {
                f"{item.get('expected_shape')}:{item.get('answer_mode')}"
                for item in results
                if not item.get("question_ok")
            }
        ),
    }


def write_baseline(baseline: dict, path: Path = EVAL_RESULT_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(baseline, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_baseline(path: Path = EVAL_RESULT_PATH) -> dict | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
