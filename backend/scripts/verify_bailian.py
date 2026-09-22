# =============================================================================
# QA Core 模块说明：backend/scripts/verify_bailian.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""用最少两次请求验证百炼 Embedding 与 Rerank 配置，不输出密钥。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.bailian import BailianClient, BailianRequestError
from app.settings import get_bailian_rag_settings


def main() -> None:
    settings = get_bailian_rag_settings()
    if settings is None:
        raise SystemExit("尚未启用百炼。请在 .env 填写 DASHSCOPE_API_KEY 和 BAILIAN_API_HOST。")

    client = BailianClient(settings)
    try:
        vectors = client.embed_texts(["普通商品签收后七天内可以申请退货。"])
        ranked = client.rerank(
            "商品签收后多久可以退货？",
            ["普通商品签收后七天内可以申请退货。", "订单物流信息需要订单编号。"],
            top_n=1,
        )
    except BailianRequestError as error:
        result = {
            "status": "failed",
            "category": error.category,
            "note": "未输出 API Key 或云端原始响应；请检查网络、VPN 和百炼配置。",
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(1) from None
    result = {
        "status": "ok",
        "embedding_model": settings.embedding_model,
        "embedding_dimensions": len(vectors[0]),
        "rerank_model": settings.rerank_model,
        "rerank_top_index": ranked[0][0],
        "note": "仅验证两个云端接口可用；不代表检索准确率或生产效果。",
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
