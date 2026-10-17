# =============================================================================
# QA Core 模块说明：backend/app/llm_provider.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""可替换的模型 Provider 边界。

业务服务不直接了解某个模型 SDK 或网络协议。当前实现只支持 OpenAI
兼容 Chat Completions；其余 Provider 可以在此合同下增加，而不会取得
QA Core 的数据库、检索或写入权限。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Protocol

from app.chat import _post_json
from app.settings import get_mixed_model_settings


class LLMProviderConfigurationError(RuntimeError):
    """Provider 无法从当前受控配置创建。"""


class LLMProviderUnavailable(RuntimeError):
    """Provider 调用失败，且不向上层暴露传输或提供商细节。"""

    def __init__(self, runtime_mode: str, reason: str) -> None:
        super().__init__(reason)
        self.runtime_mode = runtime_mode


@dataclass(frozen=True)
class LLMProviderRequest:
    system_instruction: str
    user_message: str
    temperature: float = 0.0


@dataclass(frozen=True)
class LLMProviderResponse:
    text: str
    runtime_mode: str
    runtime_ref: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LLMProvider(Protocol):
    """模型组织层唯一依赖的最小合同。"""

    def chat(self, request: LLMProviderRequest) -> LLMProviderResponse: ...


class CompatibleAPIProvider:
    """经显式配置启用的 OpenAI 兼容 Chat Completions Provider。"""

    def __init__(self, settings: Mapping[str, str | float | int]) -> None:
        self._settings = settings

    def chat(self, request: LLMProviderRequest) -> LLMProviderResponse:
        body: dict[str, object] = {
            "model": self._settings["LLM_MODEL"],
            "temperature": request.temperature,
            "max_tokens": int(self._settings.get("LLM_MAX_OUTPUT_TOKENS", 512)),
            "messages": [
                {"role": "system", "content": request.system_instruction},
                {"role": "user", "content": request.user_message},
            ],
        }
        if self._settings["MODEL_RUNTIME_MODE"] == "EXTERNAL_MODEL_APPROVED":
            # 已批准的 DeepSeek 仅负责整理双证据；关闭思考模式以限制延迟与费用。
            body["thinking"] = {"type": "disabled"}
        try:
            response = _post_json(
                str(self._settings["LLM_BASE_URL"]),
                str(self._settings["LLM_API_KEY"]),
                body,
                timeout_seconds=float(self._settings.get("LLM_TIMEOUT_SECONDS", 30.0)),
                max_retries=int(self._settings.get("LLM_MAX_RETRIES", 1)),
            )
            text = response["choices"][0]["message"]["content"].strip()
        except (
            KeyError,
            IndexError,
            AttributeError,
            TypeError,
            ValueError,
            OSError,
            RuntimeError,
        ) as error:
            raise LLMProviderUnavailable(
                str(self._settings["MODEL_RUNTIME_MODE"]), "MODEL_RESPONSE_UNAVAILABLE"
            ) from error
        if not text:
            raise LLMProviderUnavailable(
                str(self._settings["MODEL_RUNTIME_MODE"]), "MODEL_RESPONSE_EMPTY"
            )
        if len(text) > 10_000:
            raise LLMProviderUnavailable(
                str(self._settings["MODEL_RUNTIME_MODE"]), "MODEL_RESPONSE_TOO_LARGE"
            )
        prompt_tokens, completion_tokens = _usage_tokens(response)
        return LLMProviderResponse(
            text=text,
            runtime_mode=str(self._settings["MODEL_RUNTIME_MODE"]),
            runtime_ref=str(self._settings["LLM_MODEL"]),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )


class MockProvider:
    """仅用于公开合成开发与回归的无网络 Provider。"""

    def __init__(self, response: LLMProviderResponse) -> None:
        self.response = response
        self.requests: list[LLMProviderRequest] = []

    def chat(self, request: LLMProviderRequest) -> LLMProviderResponse:
        self.requests.append(request)
        return self.response


def configured_llm_provider() -> LLMProvider:
    """按现有模型门禁创建 Provider；此函数不发起网络请求。"""
    try:
        settings = get_mixed_model_settings()
    except RuntimeError as error:
        raise LLMProviderConfigurationError("MODEL_NOT_CONFIGURED") from error
    return CompatibleAPIProvider(settings)


def _usage_tokens(response: Mapping[str, object]) -> tuple[int | None, int | None]:
    usage = response.get("usage")
    if not isinstance(usage, dict):
        return None, None
    prompt_tokens = usage.get("prompt_tokens")
    completion_tokens = usage.get("completion_tokens")
    if not _is_nonnegative_int(prompt_tokens) or not _is_nonnegative_int(completion_tokens):
        return None, None
    return prompt_tokens, completion_tokens


def _is_nonnegative_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0
