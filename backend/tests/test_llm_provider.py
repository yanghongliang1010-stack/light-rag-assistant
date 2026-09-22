# =============================================================================
# QA Core 模块说明：backend/tests/test_llm_provider.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""LLM Provider 合同回归：公开合成替身不执行真实网络调用。"""

from __future__ import annotations

import unittest
from unittest import mock

from app.llm_provider import (
    CompatibleAPIProvider,
    LLMProviderConfigurationError,
    LLMProviderRequest,
    LLMProviderResponse,
    LLMProviderUnavailable,
    MockProvider,
    configured_llm_provider,
)


class LLMProviderTests(unittest.TestCase):
    def test_compatible_provider_uses_only_provider_request(self) -> None:
        provider = CompatibleAPIProvider(
            {
                "LLM_BASE_URL": "http://127.0.0.1:11434/v1/chat/completions",
                "LLM_API_KEY": "",
                "LLM_MODEL": "public-synthetic-model",
                "MODEL_RUNTIME_MODE": "LOCAL_MODEL_APPROVED",
                "LLM_TIMEOUT_SECONDS": 12.0,
                "LLM_MAX_RETRIES": 1,
            }
        )
        request = LLMProviderRequest("固定系统规则", "固定证据", temperature=0.0)

        with mock.patch(
            "app.llm_provider._post_json",
            return_value={
                "choices": [{"message": {"content": "  受控组织结果  "}}],
                "usage": {"prompt_tokens": 4, "completion_tokens": 2},
            },
        ) as post_json:
            response = provider.chat(request)

        self.assertEqual(response.text, "受控组织结果")
        self.assertEqual(response.runtime_mode, "LOCAL_MODEL_APPROVED")
        self.assertEqual(response.runtime_ref, "public-synthetic-model")
        self.assertEqual(response.prompt_tokens, 4)
        self.assertEqual(response.completion_tokens, 2)
        _, kwargs = post_json.call_args
        self.assertEqual(kwargs["timeout_seconds"], 12.0)
        self.assertEqual(kwargs["max_retries"], 1)
        body = post_json.call_args.args[2]
        self.assertEqual(body["messages"][0]["content"], "固定系统规则")
        self.assertEqual(body["messages"][1]["content"], "固定证据")

    def test_provider_hides_transport_detail(self) -> None:
        provider = CompatibleAPIProvider(
            {
                "LLM_BASE_URL": "http://127.0.0.1:11434/v1/chat/completions",
                "LLM_API_KEY": "",
                "LLM_MODEL": "public-synthetic-model",
                "MODEL_RUNTIME_MODE": "LOCAL_MODEL_APPROVED",
            }
        )
        with mock.patch(
            "app.llm_provider._post_json", side_effect=RuntimeError("secret transport detail")
        ):
            with self.assertRaisesRegex(
                LLMProviderUnavailable, "MODEL_RESPONSE_UNAVAILABLE"
            ) as ctx:
                provider.chat(LLMProviderRequest("规则", "证据"))
        self.assertEqual(ctx.exception.runtime_mode, "LOCAL_MODEL_APPROVED")
        self.assertNotIn("secret transport detail", str(ctx.exception))

    def test_external_deepseek_profile_disables_thinking_and_bounds_output(self) -> None:
        provider = CompatibleAPIProvider(
            {
                "LLM_BASE_URL": "https://api.deepseek.com/chat/completions",
                "LLM_API_KEY": "test-secret-key",
                "LLM_MODEL": "deepseek-v4-flash",
                "MODEL_RUNTIME_MODE": "EXTERNAL_MODEL_APPROVED",
                "LLM_MAX_OUTPUT_TOKENS": 512,
            }
        )
        with mock.patch(
            "app.llm_provider._post_json",
            return_value={"choices": [{"message": {"content": "受控结果"}}]},
        ) as post_json:
            provider.chat(LLMProviderRequest("固定规则", "固定证据"))
        body = post_json.call_args.args[2]
        self.assertEqual(body["thinking"], {"type": "disabled"})
        self.assertEqual(body["max_tokens"], 512)

    def test_mock_provider_never_uses_network(self) -> None:
        provider = MockProvider(
            LLMProviderResponse(
                text="公开合成回答",
                runtime_mode="MOCK_PROVIDER",
                runtime_ref="mock-provider-v1",
            )
        )
        response = provider.chat(LLMProviderRequest("规则", "证据"))
        self.assertEqual(response.runtime_mode, "MOCK_PROVIDER")
        self.assertEqual(len(provider.requests), 1)

    def test_configured_provider_maps_missing_configuration(self) -> None:
        with mock.patch(
            "app.llm_provider.get_mixed_model_settings", side_effect=RuntimeError("missing")
        ):
            with self.assertRaisesRegex(LLMProviderConfigurationError, "MODEL_NOT_CONFIGURED"):
                configured_llm_provider()


if __name__ == "__main__":
    unittest.main()
