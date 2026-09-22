# =============================================================================
# QA Core 模块说明：backend/scripts/run_deepseek_synthetic_probe.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""执行一次明确确认的 DeepSeek 公开合成连通性探针。

本脚本不读取数据库、知识库、私有文件、浏览器会话或业务问题；只发送固定
公开文本。输出不含模型正文、密钥或请求内容，因此可作为外部 Provider 的
最小连通性证据，不替代真实混合问答或浏览器验收。
"""

# ruff: noqa: E402  # 独立脚本先注册项目根目录，再导入应用模块。

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.llm_provider import LLMProviderRequest, configured_llm_provider
from app.settings import get_mixed_model_settings

EXPECTED_REPLY = "QA_CORE_DEEPSEEK_SYNTHETIC_OK"


def main() -> int:
    parser = argparse.ArgumentParser(description="DeepSeek 公开合成连通性探针")
    parser.add_argument(
        "--confirm-external-call",
        action="store_true",
        help="确认本次会发送固定公开文本并产生一次 DeepSeek API 调用。",
    )
    arguments = parser.parse_args()
    if not arguments.confirm_external_call:
        raise SystemExit("EXTERNAL_CALL_CONFIRMATION_REQUIRED")

    settings = get_mixed_model_settings()
    if settings["MODEL_RUNTIME_MODE"] != "EXTERNAL_MODEL_APPROVED":
        raise SystemExit("DEEPSEEK_EXTERNAL_CONFIGURATION_REQUIRED")

    response = configured_llm_provider().chat(
        LLMProviderRequest(
            system_instruction=(
                "You are a connectivity probe. Reply with exactly "
                "QA_CORE_DEEPSEEK_SYNTHETIC_OK and nothing else."
            ),
            user_message="This is fixed public synthetic text. Do not use tools or external context.",
        )
    )
    if response.text != EXPECTED_REPLY:
        raise SystemExit("DEEPSEEK_SYNTHETIC_RESPONSE_MISMATCH")
    print(
        json.dumps(
            {
                "provider": "deepseek",
                "model": response.runtime_ref,
                "runtime_mode": response.runtime_mode,
                "response_confirmed": True,
                "prompt_tokens": response.prompt_tokens,
                "completion_tokens": response.completion_tokens,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
