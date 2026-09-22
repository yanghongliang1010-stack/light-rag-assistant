# =============================================================================
# QA Core 模块说明：backend/scripts/run_deepseek_mixed_synthetic_probe.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""执行一次明确确认的 DeepSeek 公开合成混合链路探针。

本脚本固定构造公开问题、确定性聚合值和公开 SOP 片段，再通过生产的混合
证据组织器调用受控 Provider。它不读取数据库、知识库、私有文件、浏览器
会话或业务问题；输出也不包含模型正文、密钥或请求内容。
"""

# ruff: noqa: E402  # 独立脚本先注册项目根目录，再导入应用模块。

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.authorized_rag import AuthorizedRagResult, RagEvidence
from app.mixed_analysis import (
    ConfiguredMixedEvidenceComposer,
    MixedEvidenceBundle,
)
from app.retrieval import SearchResult
from app.settings import get_mixed_model_settings
from app.structured_metrics import MetricName, MetricQueryPlan, MetricQueryResult


def main() -> int:
    parser = argparse.ArgumentParser(description="DeepSeek 公开合成混合链路探针")
    parser.add_argument(
        "--confirm-external-call",
        action="store_true",
        help="确认本次会发送固定公开问题、聚合值和 SOP 片段并产生一次 DeepSeek API 调用。",
    )
    arguments = parser.parse_args()
    if not arguments.confirm_external_call:
        raise SystemExit("EXTERNAL_CALL_CONFIRMATION_REQUIRED")

    settings = get_mixed_model_settings()
    if settings["MODEL_RUNTIME_MODE"] != "EXTERNAL_MODEL_APPROVED":
        raise SystemExit("DEEPSEEK_EXTERNAL_CONFIGURATION_REQUIRED")

    answer = ConfiguredMixedEvidenceComposer().compose(
        "Compare the two public synthetic daily sales figures and cite the supplied SOP evidence.",
        _public_synthetic_bundle(),
    )
    if not answer.text.strip():
        raise SystemExit("DEEPSEEK_MIXED_SYNTHETIC_RESPONSE_EMPTY")
    print(
        json.dumps(
            {
                "provider": "deepseek",
                "model": answer.model_runtime_ref,
                "runtime_mode": answer.model_runtime_mode,
                "prompt_contract_version": answer.prompt_contract_version,
                "response_confirmed": True,
                "prompt_tokens": answer.prompt_tokens,
                "completion_tokens": answer.completion_tokens,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


def _public_synthetic_bundle() -> MixedEvidenceBundle:
    return MixedEvidenceBundle(
        metric_result=MetricQueryResult(
            plan=MetricQueryPlan(
                metric=MetricName.SALES_AMOUNT,
                business_dates=(date(2026, 1, 14), date(2026, 1, 15)),
                source_system="public-synthetic",
            ),
            data_version_id="public-synthetic-data-id",
            data_version_key="data-public-synthetic-v1",
            values_by_date=(
                (date(2026, 1, 14), Decimal("190.00")),
                (date(2026, 1, 15), Decimal("135.00")),
            ),
        ),
        rag_result=AuthorizedRagResult(
            text="Public synthetic SOP: verify evidence before making an operational recommendation.",
            sources=[
                SearchResult(
                    text="Public synthetic operations SOP.",
                    score=1.0,
                    position=1,
                    source="public-synthetic-sop.txt",
                    document_version_id="public-synthetic-document-id",
                )
            ],
            evidence=RagEvidence(
                knowledge_base_version_id="public-synthetic-kb-id",
                knowledge_base_version_key="kb-public-synthetic-v1",
                retrieval_contract_version="retrieval-local-v1",
                retrieval_mode="authorized_local_tfidf",
            ),
        ),
    )


if __name__ == "__main__":
    raise SystemExit(main())
