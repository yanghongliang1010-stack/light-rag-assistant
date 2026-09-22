# =============================================================================
# QA Core 模块说明：backend/tests/test_settings.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.settings import get_bailian_rag_settings, get_mixed_model_settings, load_dotenv


class BailianSettingsTests(unittest.TestCase):
    def test_testing_mode_does_not_load_dotenv(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            dotenv = Path(directory) / ".env"
            dotenv.write_text("QA_CORE_EXECUTION_RECORDING_ENABLED=true\n", encoding="utf-8")
            with patch.dict(os.environ, {"QA_CORE_TESTING": "true"}, clear=True):
                load_dotenv(dotenv)
                self.assertNotIn("QA_CORE_EXECUTION_RECORDING_ENABLED", os.environ)

    def test_auto_without_configuration_uses_local_mode(self) -> None:
        with (
            patch.dict(os.environ, {"RAG_PROVIDER": "auto"}, clear=True),
            patch("app.settings.load_dotenv"),
        ):
            self.assertIsNone(get_bailian_rag_settings())

    def test_local_provider_ignores_existing_cloud_key(self) -> None:
        environment = {
            "RAG_PROVIDER": "local",
            "DASHSCOPE_API_KEY": "test-secret-key",
            "BAILIAN_API_HOST": "https://llm-example.cn-beijing.maas.aliyuncs.com",
        }
        with patch.dict(os.environ, environment, clear=True), patch("app.settings.load_dotenv"):
            self.assertIsNone(get_bailian_rag_settings())

    def test_workspace_host_builds_two_different_api_paths(self) -> None:
        environment = {
            "RAG_PROVIDER": "bailian",
            "DASHSCOPE_API_KEY": "test-secret-key",
            "BAILIAN_API_HOST": "llm-example.cn-beijing.maas.aliyuncs.com/some/copied/path",
        }
        with patch.dict(os.environ, environment, clear=True), patch("app.settings.load_dotenv"):
            settings = get_bailian_rag_settings()
        assert settings is not None
        self.assertEqual(
            settings.embedding_url,
            "https://llm-example.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/embeddings",
        )
        self.assertEqual(
            settings.rerank_url,
            "https://llm-example.cn-beijing.maas.aliyuncs.com/compatible-api/v1/reranks",
        )

    def test_partial_configuration_is_rejected_without_leaking_key(self) -> None:
        environment = {"RAG_PROVIDER": "bailian", "DASHSCOPE_API_KEY": "test-secret-key"}
        with patch.dict(os.environ, environment, clear=True), patch("app.settings.load_dotenv"):
            with self.assertRaises(RuntimeError) as context:
                get_bailian_rag_settings()
        self.assertNotIn("test-secret-key", str(context.exception))

    def test_invalid_embedding_dimension_is_rejected(self) -> None:
        environment = {
            "RAG_PROVIDER": "bailian",
            "DASHSCOPE_API_KEY": "test-secret-key",
            "BAILIAN_API_HOST": "https://llm-example.cn-beijing.maas.aliyuncs.com",
            "BAILIAN_EMBEDDING_DIMENSIONS": "999",
        }
        with patch.dict(os.environ, environment, clear=True), patch("app.settings.load_dotenv"):
            with self.assertRaises(RuntimeError):
                get_bailian_rag_settings()

    def test_non_aliyun_endpoint_is_rejected_before_key_can_be_sent(self) -> None:
        environment = {
            "RAG_PROVIDER": "bailian",
            "DASHSCOPE_API_KEY": "test-secret-key",
            "BAILIAN_API_HOST": "https://example.test",
        }
        with patch.dict(os.environ, environment, clear=True), patch("app.settings.load_dotenv"):
            with self.assertRaises(RuntimeError) as context:
                get_bailian_rag_settings()
        self.assertNotIn("test-secret-key", str(context.exception))

    def test_placeholder_key_is_not_treated_as_real_configuration(self) -> None:
        environment = {
            "RAG_PROVIDER": "auto",
            "DASHSCOPE_API_KEY": "replace_with_your_key",
            "BAILIAN_API_HOST": "https://llm-example.cn-beijing.maas.aliyuncs.com",
        }
        with patch.dict(os.environ, environment, clear=True), patch("app.settings.load_dotenv"):
            with self.assertRaises(RuntimeError):
                get_bailian_rag_settings()


class MixedModelSettingsTests(unittest.TestCase):
    def test_local_loopback_model_can_omit_api_key(self) -> None:
        environment = {
            "LLM_BASE_URL": "http://127.0.0.1:11434/v1/chat/completions",
            "LLM_MODEL": "public-synthetic-model",
        }
        with patch.dict(os.environ, environment, clear=True), patch("app.settings.load_dotenv"):
            settings = get_mixed_model_settings()
        self.assertEqual(settings["MODEL_RUNTIME_MODE"], "LOCAL_MODEL_APPROVED")
        self.assertEqual(settings["LLM_API_KEY"], "")
        self.assertEqual(settings["LLM_TIMEOUT_SECONDS"], 30.0)
        self.assertEqual(settings["LLM_MAX_RETRIES"], 1)

    def test_external_model_requires_explicit_switch_and_key(self) -> None:
        environment = {
            "LLM_BASE_URL": "https://example.test/v1/chat/completions",
            "LLM_MODEL": "public-synthetic-model",
            "LLM_API_KEY": "test-secret-key",
            "QA_CORE_EXTERNAL_AI_ENABLED": "false",
        }
        with patch.dict(os.environ, environment, clear=True), patch("app.settings.load_dotenv"):
            with self.assertRaisesRegex(RuntimeError, "外部模型尚未启用"):
                get_mixed_model_settings()

    def test_external_model_uses_external_approved_mode_after_explicit_switch(self) -> None:
        environment = {
            "LLM_BASE_URL": "https://api.deepseek.com/chat/completions",
            "LLM_MODEL": "deepseek-v4-flash",
            "LLM_API_KEY": "test-secret-key",
            "QA_CORE_EXTERNAL_AI_ENABLED": "true",
            "QA_CORE_EXTERNAL_AI_PROVIDER": "deepseek",
        }
        with patch.dict(os.environ, environment, clear=True), patch("app.settings.load_dotenv"):
            settings = get_mixed_model_settings()
        self.assertEqual(settings["MODEL_RUNTIME_MODE"], "EXTERNAL_MODEL_APPROVED")

    def test_external_model_rejects_unapproved_provider_or_endpoint(self) -> None:
        environment = {
            "LLM_BASE_URL": "https://example.test/chat/completions",
            "LLM_MODEL": "deepseek-v4-flash",
            "LLM_API_KEY": "test-secret-key",
            "QA_CORE_EXTERNAL_AI_ENABLED": "true",
            "QA_CORE_EXTERNAL_AI_PROVIDER": "other-provider",
        }
        with patch.dict(os.environ, environment, clear=True), patch("app.settings.load_dotenv"):
            with self.assertRaisesRegex(RuntimeError, "DeepSeek Provider"):
                get_mixed_model_settings()

    def test_model_transport_timeout_and_retry_bounds_are_enforced(self) -> None:
        environment = {
            "LLM_BASE_URL": "http://127.0.0.1:11434/v1/chat/completions",
            "LLM_MODEL": "public-synthetic-model",
            "LLM_TIMEOUT_SECONDS": "121",
        }
        with patch.dict(os.environ, environment, clear=True), patch("app.settings.load_dotenv"):
            with self.assertRaisesRegex(RuntimeError, "LLM_TIMEOUT_SECONDS"):
                get_mixed_model_settings()


if __name__ == "__main__":
    unittest.main()
