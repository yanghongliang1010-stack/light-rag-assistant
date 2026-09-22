# =============================================================================
# QA Core 模块说明：backend/tests/test_chat.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import ssl
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import URLError

from app.chat import _post_json, answer_question
from app.retrieval import TfidfRetriever


class ChatTests(unittest.TestCase):
    def test_cloud_generation_uses_verified_https_context(self) -> None:
        response = MagicMock()
        response.read.return_value = b'{"choices": []}'
        response.__enter__.return_value = response

        with patch("app.chat.urlopen", return_value=response) as request:
            result = _post_json(
                "https://example.test/v1/chat/completions", "test-key", {"model": "test"}
            )

        context = request.call_args.kwargs["context"]
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertEqual(result, {"choices": []})

    def test_answer_contains_model_text_and_retrieval_sources(self) -> None:
        retriever = TfidfRetriever(["RAG 先检索资料。", "FastAPI 提供接口。"])
        settings = {
            "LLM_BASE_URL": "https://example.test/v1/chat/completions",
            "LLM_API_KEY": "test-key",
            "LLM_MODEL": "test-model",
        }
        fake_response = {"choices": [{"message": {"content": "RAG 会先检索资料再回答。"}}]}
        with (
            patch("app.chat.get_llm_settings", return_value=settings),
            patch("app.chat._post_json", return_value=fake_response),
        ):
            answer = answer_question("RAG 怎么工作？", retriever)
        self.assertEqual(answer.text, "RAG 会先检索资料再回答。")
        self.assertEqual(len(answer.sources), 2)
        self.assertIn("检索", answer.sources[0].text)

    def test_model_request_retries_a_transient_network_failure_once(self) -> None:
        response = MagicMock()
        response.read.return_value = b'{"choices": []}'
        response.__enter__.return_value = response
        with (
            patch("app.chat.urlopen", side_effect=[URLError("synthetic"), response]) as urlopen,
            patch("app.chat._retry_pause") as retry_pause,
        ):
            result = _post_json(
                "https://example.test/v1/chat/completions",
                "test-key",
                {"model": "test"},
                timeout_seconds=12,
                max_retries=1,
            )

        self.assertEqual(result, {"choices": []})
        self.assertEqual(urlopen.call_count, 2)
        retry_pause.assert_called_once_with(0)

    def test_model_timeout_retries_once_then_returns_safe_retrieval_fallback(self) -> None:
        retriever = TfidfRetriever(["RAG 先检索资料。"], sources=["guide.txt"])
        settings = {
            "LLM_BASE_URL": "https://example.test/v1/chat/completions",
            "LLM_API_KEY": "test-key",
            "LLM_MODEL": "test-model",
            "LLM_TIMEOUT_SECONDS": 1.0,
            "LLM_MAX_RETRIES": 1,
        }
        with (
            patch("app.chat.get_llm_settings", return_value=settings),
            patch("app.chat.urlopen", side_effect=[TimeoutError(), TimeoutError()]) as urlopen,
            patch("app.chat._retry_pause") as retry_pause,
        ):
            answer = answer_question("RAG 怎么工作？", retriever)

        self.assertEqual(answer.mode, "retrieval_fallback")
        self.assertIn("相关原文", answer.text)
        self.assertEqual(urlopen.call_count, 2)
        retry_pause.assert_called_once_with(0)

    def test_missing_api_key_uses_retrieval_fallback(self) -> None:
        retriever = TfidfRetriever(
            ["RAG 会先检索资料。", "FastAPI 提供接口。"], sources=["guide.txt", "api.txt"]
        )
        with patch("app.chat.get_llm_settings", side_effect=RuntimeError("missing")):
            answer = answer_question("RAG 如何检索？", retriever)
        self.assertEqual(answer.mode, "retrieval_fallback")
        self.assertIn("本地检索", answer.text)
        self.assertEqual(answer.sources[0].source, "guide.txt")

    def test_fallback_does_not_invent_answer_without_match(self) -> None:
        retriever = TfidfRetriever(["苹果适合做派。"], sources=["food.txt"])
        with patch("app.chat.get_llm_settings", side_effect=RuntimeError("missing")):
            answer = answer_question("火星温度是多少？", retriever)
        self.assertEqual(answer.text, "本地资料中没有足够信息。")
        self.assertEqual(answer.sources, [])
