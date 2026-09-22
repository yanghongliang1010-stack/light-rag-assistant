# =============================================================================
# QA Core 模块说明：backend/tests/test_agent_eval.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""多 Agent 评测集约束与基线产物的公开合成回归。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from app.agent_eval import EVAL_CASES, assert_eval_cases

ROOT = Path(__file__).resolve().parents[1]
BASELINE_PATH = ROOT / "benchmarks/results/agent_eval_baseline_latest.json"


class AgentEvalContractTests(unittest.TestCase):
    def test_eval_case_set_covers_five_domains_and_all_evidence_shapes(self) -> None:
        assert_eval_cases()
        intents = {case.expected_intent for case in EVAL_CASES}
        self.assertTrue(
            {
                "structured_metric",
                "rag_document",
                "mixed_analysis",
                "finance_metric",
                "crm_metric",
                "trend_metric",
                "expense_query",
                "lead_query",
                "refund_query",
            }.issubset(intents)
        )
        shapes = {case.expected_shape for case in EVAL_CASES}
        self.assertTrue({"fact", "trend"}.issubset(shapes))

    def test_latest_baseline_artifact_exists_and_is_safe(self) -> None:
        self.assertTrue(BASELINE_PATH.is_file(), "请先运行 scripts/run_agent_eval.py")
        baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(baseline["contract_version"], "multi-agent-eval-synthetic-v1")
        self.assertEqual(baseline["case_count"], len(EVAL_CASES))
        self.assertFalse(baseline["model_called"])
        self.assertEqual(baseline["estimated_cost_usd"], 0.0)
        body = BASELINE_PATH.read_text(encoding="utf-8")
        for forbidden in ("销售额", "退货", "售后政策", "发货规则", "报销", "商机", "退款"):
            self.assertNotIn(forbidden, body)


if __name__ == "__main__":
    unittest.main()
