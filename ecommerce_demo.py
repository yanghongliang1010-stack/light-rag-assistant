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
