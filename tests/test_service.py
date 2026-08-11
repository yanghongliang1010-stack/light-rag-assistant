import os
import tempfile
import unittest
from pathlib import Path

os.environ["RAG_PROVIDER"] = "local"
from unittest.mock import patch

from app.commerce import CommerceStore
from app.document_store import DocumentStore
from app.memory import ConversationMemory
from app.routing import Intent
from app.service import EcommerceAssistant


PRODUCTS = """[
  {"product_id":"P1001","name":"轻羽降噪耳机","price":399.0,"stock":28,"status":"在售","description":"演示"}
]"""
ORDERS = """[
  {"order_id":"ORD-10001","product_id":"P1001","product_name":"轻羽降噪耳机","amount":399.0,"status":"运输中","logistics":"杭州中转"}
]"""


class EcommerceAssistantTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        (root / "products.json").write_text(PRODUCTS, encoding="utf-8")
        (root / "orders.json").write_text(ORDERS, encoding="utf-8")
        self.documents = DocumentStore(root / "documents")
        self.documents.add("faq.txt", "普通商品支付后四十八小时内发货。知识库回答必须返回来源。".encode("utf-8"))
        self.memory = ConversationMemory()
        self.assistant = EcommerceAssistant(self.documents, CommerceStore(root), self.memory)

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_product_tool_returns_real_mock_data(self) -> None:
        result = self.assistant.handle("s1", "P1001 商品多少钱？")
        self.assertEqual(result.decision.intent, Intent.PRODUCT_QUERY)
        self.assertEqual(result.tool_name, "get_product")
        self.assertIn("399.00", result.answer)

    def test_product_followup_uses_same_session_fact(self) -> None:
        self.assistant.handle("s1", "查询商品 P1001")
        result = self.assistant.handle("s1", "它的库存还有多少？")
        self.assertIn("P1001", result.resolved_question)
        self.assertIn("库存 28", result.answer)

    def test_order_tool_returns_readonly_mock_data(self) -> None:
        result = self.assistant.handle("s1", "订单 ORD-10001 的物流？")
        self.assertEqual(result.tool_name, "get_order")
        self.assertIn("杭州中转", result.answer)

    def test_unknown_order_is_explained(self) -> None:
        result = self.assistant.handle("s1", "查询订单 ORD-99999")
        self.assertIn("未找到", result.answer)

    def test_order_without_id_asks_for_id(self) -> None:
        result = self.assistant.handle("s1", "帮我查询订单")
        self.assertIn("请提供订单编号", result.answer)

    def test_refund_never_mutates_order(self) -> None:
        before = self.assistant.commerce.get_order("ORD-10001")
        result = self.assistant.handle("s1", "给 ORD-10001 退款")
        after = self.assistant.commerce.get_order("ORD-10001")
        self.assertTrue(result.needs_human_confirmation)
        self.assertEqual(result.tool_name, "request_human_confirmation")
        self.assertEqual(before, after)

    def test_document_list_uses_local_tool(self) -> None:
        result = self.assistant.handle("s1", "我上传了哪些文档？")
        self.assertEqual(result.tool_name, "list_documents")
        self.assertIn("faq.txt", result.answer)

    def test_document_upload_intent_explains_endpoint(self) -> None:
        result = self.assistant.handle("s1", "如何上传文档？")
        self.assertEqual(result.tool_name, "explain_document_upload")
        self.assertIn("/api/v1/documents", result.answer)

    def test_knowledge_qa_works_without_api_key(self) -> None:
        with patch("app.chat.get_llm_settings", side_effect=RuntimeError("missing")):
            result = self.assistant.handle("s1", "答案为什么要返回来源？")
        self.assertEqual(result.answer_mode, "retrieval_fallback")
        self.assertIn("返回来源", result.answer)
        self.assertEqual(result.sources[0].source, "faq.txt")

    def test_two_sessions_do_not_share_order_context(self) -> None:
        self.assistant.handle("s1", "查询订单 ORD-10001")
        result = self.assistant.handle("s2", "这个订单到哪了？")
        self.assertNotIn("ORD-10001", result.resolved_question)


if __name__ == "__main__":
    unittest.main()
