# =============================================================================
# QA Core 模块说明：backend/scripts/demos/ecommerce_demo.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""无需 API Key 的端到端演示：运行 `.venv/bin/python ecommerce_demo.py`。"""

from pathlib import Path
from tempfile import TemporaryDirectory

from app.commerce import CommerceStore
from app.document_store import DocumentStore
from app.memory import ConversationMemory
from app.service import EcommerceAssistant


def main() -> None:
    with TemporaryDirectory() as directory:
        documents = DocumentStore(Path(directory))
        documents.add("ecommerce_faq.txt", Path("data/ecommerce_faq.txt").read_bytes())
        assistant = EcommerceAssistant(documents, CommerceStore(Path("data")), ConversationMemory())
        questions = [
            "轻羽降噪耳机多少钱？",
            "它的库存还有多少？",
            "查询订单 ORD-10001 的物流",
            "这个订单可以退款吗？",
            "商品多久发货？",
        ]
        for question in questions:
            result = assistant.handle("demo-user", question)
            print(f"\n用户：{question}")
            print(
                f"路由：{result.decision.intent.value} / {result.tool_name or result.answer_mode}"
            )
            print(f"助手：{result.answer}")


if __name__ == "__main__":
    main()
