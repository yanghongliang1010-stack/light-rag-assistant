"""回归入口不能继承开发机的私有数据库、日志或模型配置。"""

import unittest

from scripts.run_public_tests import public_test_environment


class PublicTestRunnerTests(unittest.TestCase):
    def test_private_parent_configuration_is_removed_before_test_imports(self) -> None:
        parent = {
            "PATH": "/public-test/bin",
            "QA_CORE_ENV": "pilot",
            "QA_CORE_DATABASE_URL": "synthetic-private-database",
            "QA_CORE_PRIVATE_ROOT": "/synthetic-private",
            "QA_CORE_LOG_ROOT": "/synthetic-private/logs",
            "QA_CORE_CATALOG_PATH": "/synthetic-private/catalog.json",
            "QA_CORE_EXTERNAL_AI_ENABLED": "true",
            "QA_CORE_PI_EXTERNAL_MODEL_ENABLED": "true",
            "QA_CORE_AGENT_RUNTIME": "pi",
            "LLM_API_KEY": "synthetic-key",
            "LLM_BASE_URL": "https://synthetic-provider.invalid",
            "BAILIAN_API_KEY": "synthetic-key",
            "DASHSCOPE_API_KEY": "synthetic-key",
            "DEEPSEEK_API_KEY": "synthetic-key",
            "OPENAI_API_KEY": "synthetic-key",
            "ANTHROPIC_API_KEY": "synthetic-key",
            "RAG_PROVIDER": "bailian",
            "MODEL_PROVIDER": "external",
        }
        clean = public_test_environment(parent)
        self.assertEqual(parent["QA_CORE_ENV"], "pilot")
        self.assertEqual(clean["PATH"], parent["PATH"])
        for key in (
            "QA_CORE_DATABASE_URL",
            "QA_CORE_PRIVATE_ROOT",
            "QA_CORE_LOG_ROOT",
            "QA_CORE_CATALOG_PATH",
            "LLM_API_KEY",
            "LLM_BASE_URL",
            "BAILIAN_API_KEY",
            "DASHSCOPE_API_KEY",
            "DEEPSEEK_API_KEY",
            "OPENAI_API_KEY",
            "ANTHROPIC_API_KEY",
        ):
            self.assertNotIn(key, clean)
        self.assertEqual(clean["QA_CORE_ENV"], "test")
        self.assertEqual(clean["QA_CORE_TESTING"], "true")
        self.assertEqual(clean["QA_CORE_EXTERNAL_AI_ENABLED"], "false")
        self.assertEqual(clean["QA_CORE_PI_EXTERNAL_MODEL_ENABLED"], "false")
        self.assertEqual(clean["QA_CORE_AGENT_RUNTIME"], "qa_core")
        self.assertEqual(clean["QA_CORE_CATALOG_SOURCE"], "bundled")
        self.assertEqual(clean["RAG_PROVIDER"], "local")
        self.assertEqual(clean["MODEL_PROVIDER"], "disabled")

    def test_unknown_private_configuration_cannot_escape_via_a_new_flag(self) -> None:
        clean = public_test_environment({"QA_CORE_FUTURE_PRIVATE_PATH": "/synthetic-private"})
        self.assertNotIn("QA_CORE_FUTURE_PRIVATE_PATH", clean)
