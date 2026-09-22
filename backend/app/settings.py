# =============================================================================
# QA Core 模块说明：backend/app/settings.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""读取本地模型配置；真实密钥只保存在 .env，不写入代码。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

REQUIRED_SETTINGS = ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL")
DEEPSEEK_PROVIDER = "deepseek"
DEEPSEEK_CHAT_COMPLETIONS_URL = "https://api.deepseek.com/chat/completions"
DEEPSEEK_FLASH_MODEL = "deepseek-v4-flash"


@dataclass(frozen=True)
class BailianRagSettings:
    """阿里云百炼文本向量与重排序配置。"""

    api_key: str
    embedding_url: str
    rerank_url: str
    embedding_model: str = "text-embedding-v4"
    rerank_model: str = "qwen3-rerank"
    embedding_dimensions: int = 1024
    timeout_seconds: float = 20.0
    max_retries: int = 1
    candidate_k: int = 20


DEFAULT_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


def load_dotenv(path: Path = DEFAULT_ENV_PATH) -> None:
    """从仓库根目录加载简单的 KEY=value 配置，且不覆盖已有环境变量。"""
    # 测试必须只使用测试进程显式提供的配置，不能意外继承 Pilot 的 .env。
    if os.getenv("QA_CORE_TESTING", "false").strip().lower() == "true":
        return
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", maxsplit=1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def get_llm_settings() -> dict[str, str | float | int]:
    """兼容旧文档问答入口，但复用同一外部模型安全门禁。"""
    return get_mixed_model_settings()


def get_mixed_model_settings() -> dict[str, str | float | int]:
    """读取混合分析模型配置，并阻止未经明确开关的外部调用。

    本机回环模型可以不使用 API Key；外部模型必须同时提供 Key 并显式
    设置 ``QA_CORE_EXTERNAL_AI_ENABLED=true``。该函数只读取配置，不发起网络请求。
    """
    load_dotenv()
    base_url = os.getenv("LLM_BASE_URL", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    if not base_url or not model:
        raise RuntimeError("尚未配置 LLM_BASE_URL、LLM_MODEL。")

    parsed = urlsplit(base_url)
    hostname = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not hostname:
        raise RuntimeError("LLM_BASE_URL 必须是完整 HTTP(S) 地址。")

    is_local = hostname in {"127.0.0.1", "::1", "localhost"}
    if not is_local:
        if os.getenv("QA_CORE_EXTERNAL_AI_ENABLED", "false").strip().lower() != "true":
            raise RuntimeError("外部模型尚未启用：请显式设置 QA_CORE_EXTERNAL_AI_ENABLED=true。")
        if not api_key:
            raise RuntimeError("外部模型缺少 LLM_API_KEY。")
        provider = os.getenv("QA_CORE_EXTERNAL_AI_PROVIDER", "").strip().lower()
        if provider != DEEPSEEK_PROVIDER:
            raise RuntimeError("外部模型仅允许已批准的 DeepSeek Provider。")
        if base_url.rstrip("/") != DEEPSEEK_CHAT_COMPLETIONS_URL:
            raise RuntimeError("DeepSeek 必须使用受控的 Chat Completions 地址。")
        if model != DEEPSEEK_FLASH_MODEL:
            raise RuntimeError("外部模型仅允许已批准的 deepseek-v4-flash。")
    return {
        "LLM_BASE_URL": base_url,
        "LLM_API_KEY": api_key,
        "LLM_MODEL": model,
        "MODEL_RUNTIME_MODE": "LOCAL_MODEL_APPROVED" if is_local else "EXTERNAL_MODEL_APPROVED",
        **_llm_transport_settings(),
    }


def _llm_transport_settings() -> dict[str, float | int]:
    """读取模型请求的有限等待与重试上限。"""
    return {
        "LLM_TIMEOUT_SECONDS": _bounded_float(
            "LLM_TIMEOUT_SECONDS", default=30.0, minimum=1.0, maximum=120.0
        ),
        "LLM_MAX_RETRIES": _bounded_int("LLM_MAX_RETRIES", default=1, minimum=0, maximum=2),
        "LLM_MAX_OUTPUT_TOKENS": _bounded_int(
            "LLM_MAX_OUTPUT_TOKENS", default=512, minimum=64, maximum=2048
        ),
    }


def get_bailian_rag_settings() -> BailianRagSettings | None:
    """读取可选百炼配置；完全未配置时返回 None，部分配置时明确报错。"""
    load_dotenv()
    provider = os.getenv("RAG_PROVIDER", "auto").strip().lower() or "auto"
    if provider not in {"auto", "local", "bailian"}:
        raise RuntimeError("RAG_PROVIDER 只能填写 auto、local 或 bailian。")
    if provider == "local":
        return None

    api_key = os.getenv("DASHSCOPE_API_KEY", "").strip()
    api_host = os.getenv("BAILIAN_API_HOST", "").strip()
    embedding_url = os.getenv("BAILIAN_EMBEDDING_URL", "").strip()
    rerank_url = os.getenv("BAILIAN_RERANK_URL", "").strip()

    if _is_placeholder(api_key):
        api_key = ""
    if not any((api_key, api_host, embedding_url, rerank_url)) and provider == "auto":
        return None
    if not api_key:
        raise RuntimeError("已填写百炼地址，但缺少 DASHSCOPE_API_KEY。")

    if api_host:
        host = _normalize_api_host(api_host)
        embedding_url = embedding_url or f"{host}/compatible-mode/v1/embeddings"
        rerank_url = rerank_url or f"{host}/compatible-api/v1/reranks"
    if not embedding_url or not rerank_url:
        raise RuntimeError("百炼配置不完整：请填写 BAILIAN_API_HOST，或分别填写两个完整接口地址。")

    dimensions = _bounded_int(
        "BAILIAN_EMBEDDING_DIMENSIONS", default=1024, minimum=64, maximum=2048
    )
    if dimensions not in {64, 128, 256, 512, 768, 1024, 1536, 2048}:
        raise RuntimeError("BAILIAN_EMBEDDING_DIMENSIONS 不是 text-embedding-v4 支持的维度。")

    return BailianRagSettings(
        api_key=api_key,
        embedding_url=_require_https_url("BAILIAN_EMBEDDING_URL", embedding_url),
        rerank_url=_require_https_url("BAILIAN_RERANK_URL", rerank_url),
        embedding_model=os.getenv("BAILIAN_EMBEDDING_MODEL", "text-embedding-v4").strip()
        or "text-embedding-v4",
        rerank_model=os.getenv("BAILIAN_RERANK_MODEL", "qwen3-rerank").strip() or "qwen3-rerank",
        embedding_dimensions=dimensions,
        timeout_seconds=_bounded_float(
            "BAILIAN_TIMEOUT_SECONDS", default=20.0, minimum=1.0, maximum=60.0
        ),
        max_retries=_bounded_int("BAILIAN_MAX_RETRIES", default=1, minimum=0, maximum=2),
        candidate_k=_bounded_int("RAG_CANDIDATE_K", default=20, minimum=3, maximum=100),
    )


def bailian_rag_status() -> tuple[bool, str]:
    """返回不包含密钥的云端检索配置状态。"""
    try:
        settings = get_bailian_rag_settings()
    except RuntimeError as error:
        return False, str(error)
    if settings is None:
        return False, "未配置百炼，当前使用本地 TF-IDF。"
    return True, "百炼配置已加载；首次知识问答才会发起网络请求。"


def _normalize_api_host(value: str) -> str:
    candidate = value if "://" in value else f"https://{value}"
    parsed = urlsplit(candidate)
    if not _is_allowed_bailian_url(parsed):
        raise RuntimeError("BAILIAN_API_HOST 必须是有效的 HTTPS 地址。")
    return f"https://{parsed.hostname}"


def _require_https_url(name: str, value: str) -> str:
    parsed = urlsplit(value)
    if not _is_allowed_bailian_url(parsed):
        raise RuntimeError(f"{name} 必须是阿里云官方 aliyuncs.com 域名的完整 HTTPS 地址。")
    return value.rstrip("/")


def _is_allowed_bailian_url(parsed: object) -> bool:
    scheme = getattr(parsed, "scheme", "")
    hostname = getattr(parsed, "hostname", None)
    username = getattr(parsed, "username", None)
    password = getattr(parsed, "password", None)
    return (
        scheme == "https"
        and isinstance(hostname, str)
        and (hostname == "aliyuncs.com" or hostname.endswith(".aliyuncs.com"))
        and username is None
        and password is None
    )


def _bounded_int(name: str, *, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as error:
        raise RuntimeError(f"{name} 必须是整数。") from error
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} 必须在 {minimum} 到 {maximum} 之间。")
    return value


def _bounded_float(name: str, *, default: float, minimum: float, maximum: float) -> float:
    raw = os.getenv(name, str(default)).strip()
    try:
        value = float(raw)
    except ValueError as error:
        raise RuntimeError(f"{name} 必须是数字。") from error
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} 必须在 {minimum} 到 {maximum} 之间。")
    return value


def _is_placeholder(value: str) -> bool:
    normalized = value.lower()
    return not value or any(
        marker in normalized for marker in ("replace_with", "your_key", "sk-xxx", "示例")
    )
