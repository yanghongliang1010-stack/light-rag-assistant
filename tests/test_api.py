import os
import unittest

os.environ["RAG_PROVIDER"] = "local"

from fastapi import HTTPException

from app.main import app, chat, get_order, get_product, health
from app.schemas import ChatRequest


class ApiTests(unittest.TestCase):
    def test_versioned_health_route_is_registered(self) -> None:
        paths = {route.path for route in app.routes}
        self.assertIn("/api/v1/health", paths)
        self.assertIn("/api/v1/chat", paths)

    def test_health_response_does_not_require_llm(self) -> None:
        response = health()
        self.assertEqual(response.status, "ok")
        self.assertFalse(response.llm_required)

    def test_legacy_routes_are_kept(self) -> None:
        paths = {route.path for route in app.routes}
        self.assertIn("/health", paths)
        self.assertIn("/chat", paths)
        self.assertIn("/documents", paths)

    def test_product_endpoint_is_readonly(self) -> None:
        response = get_product("P1001")
        self.assertEqual(response.name, "轻羽降噪耳机")

    def test_unknown_product_returns_404(self) -> None:
        with self.assertRaises(HTTPException) as context:
            get_product("P9999")
        self.assertEqual(context.exception.status_code, 404)

    def test_order_endpoint_returns_mock_order(self) -> None:
        response = get_order("ORD-10001")
        self.assertEqual(response.status, "运输中")

    def test_chat_response_exposes_route_and_session(self) -> None:
        response = chat(ChatRequest(session_id="api-test", question="P1001 商品多少钱？"))
        self.assertEqual(response.intent, "product_query")
        self.assertEqual(response.session_id, "api-test")
        self.assertEqual(response.tool_name, "get_product")


if __name__ == "__main__":
    unittest.main()
