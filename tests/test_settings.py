import os
import unittest
from unittest.mock import patch

from app.settings import get_bailian_rag_settings


class BailianSettingsTests(unittest.TestCase):
    def test_auto_without_configuration_uses_local_mode(self) -> None:
        with patch.dict(os.environ, {"RAG_PROVIDER": "auto"}, clear=True), patch("app.settings.load_dotenv"):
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


if __name__ == "__main__":
    unittest.main()
