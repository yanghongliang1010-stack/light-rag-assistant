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

    def test_legacy_documents_remain_retrieval_only_even_with_model_configuration(self) -> None:
        retriever = TfidfRetriever(
            ["RAG 先检索资料。", "FastAPI 提供接口。"], sources=["guide.txt", "api.txt"]
        )
        with (
            patch(
                "app.settings.get_llm_settings", return_value={"LLM_MODEL": "configured-synthetic"}
            ) as settings,
            patch("app.chat._post_json") as post_json,
        ):
            answer = answer_question("RAG 怎么工作？", retriever)
        self.assertEqual(answer.mode, "retrieval_fallback")
        self.assertIn("RAG 先检索资料。", answer.text)
        self.assertEqual(answer.sources[0].source, "guide.txt")
        settings.assert_not_called()
        post_json.assert_not_called()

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

    def test_legacy_documents_do_not_trigger_model_timeout_or_retries(self) -> None:
        retriever = TfidfRetriever(["RAG 先检索资料。"], sources=["guide.txt"])
        with (
            patch("app.chat.urlopen", side_effect=TimeoutError()) as urlopen,
            patch("app.chat._retry_pause") as retry_pause,
        ):
            answer = answer_question("RAG 怎么工作？", retriever)
        self.assertEqual(answer.mode, "retrieval_fallback")
        self.assertIn("相关原文", answer.text)
        urlopen.assert_not_called()
        retry_pause.assert_not_called()

    def test_missing_api_key_uses_retrieval_fallback(self) -> None:
        retriever = TfidfRetriever(
            ["RAG 会先检索资料。", "FastAPI 提供接口。"], sources=["guide.txt", "api.txt"]
        )
        answer = answer_question("RAG 如何检索？", retriever)
        self.assertEqual(answer.mode, "retrieval_fallback")
        self.assertIn("本地检索", answer.text)
        self.assertEqual(answer.sources[0].source, "guide.txt")

    def test_fallback_does_not_invent_answer_without_match(self) -> None:
        retriever = TfidfRetriever(["苹果适合做派。"], sources=["food.txt"])
        answer = answer_question("火星温度是多少？", retriever)
        self.assertEqual(answer.text, "本地资料中没有足够信息。")
        self.assertEqual(answer.sources, [])
