"""读取本地模型配置；真实密钥只保存在 .env，不写入代码。"""

from __future__ import annotations

import os
from pathlib import Path


REQUIRED_SETTINGS = ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL")


def load_dotenv(path: Path = Path(".env")) -> None:
    """加载简单的 KEY=value 配置，且不覆盖已经设置的系统环境变量。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", maxsplit=1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def get_llm_settings() -> dict[str, str]:
    load_dotenv()
    missing = [name for name in REQUIRED_SETTINGS if not os.getenv(name)]
    if missing:
        joined = "、".join(missing)
        raise RuntimeError(f"尚未配置 {joined}。请复制 .env.example 为 .env 后填写。")
    return {name: os.environ[name] for name in REQUIRED_SETTINGS}
