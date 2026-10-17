"""真实模型固定公开文本烟测；只输出断言与token数量，不输出凭据或模型正文。"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(
        description="仅发送固定公开合成提示词的真实模型冒烟；需要明确允许外部调用。"
    )
    parser.add_argument("--allow-external", action="store_true")
    if not parser.parse_args().allow_external:
        raise SystemExit("未指定 --allow-external，不进行模型调用。")
    from app.llm_provider import CompatibleAPIProvider, LLMProviderRequest
    from app.settings import get_mixed_model_settings

    settings = get_mixed_model_settings()
    settings["LLM_MAX_OUTPUT_TOKENS"] = 128
    settings["LLM_TIMEOUT_SECONDS"] = 45
    settings["LLM_MAX_RETRIES"] = 0
    provider = CompatibleAPIProvider(settings)
    cases = [
        ("response", "只返回 QA_CORE_SMOKE_OK", lambda text: "QA_CORE_SMOKE_OK" in text),
        (
            "structured",
            '只返回JSON对象，不要代码围栏：商品名为公开合成杯，库存为3，请返回 {"name":"公开合成杯","stock":3}',
            lambda text: json.loads(text)["stock"] == 3,
        ),
        (
            "missing-fact",
            '只返回JSON对象，不要代码围栏：商品只有名称，没有成本。请返回 {"cost":null}，不得编造成本。',
            lambda text: json.loads(text)["cost"] is None,
        ),
    ]
    failed = 0
    for name, prompt, check in cases:
        start = time.monotonic()
        try:
            result = provider.chat(
                LLMProviderRequest(
                    system_instruction="你是公开合成测试助手。严格遵循指定输出格式，不访问任何真实业务数据。",
                    user_message=prompt,
                )
            )
            ok = check(result.text)
            failed += not ok
            print(
                json.dumps(
                    {
                        "case": name,
                        "passed": ok,
                        "duration_seconds": round(time.monotonic() - start, 2),
                        "prompt_tokens": result.prompt_tokens,
                        "completion_tokens": result.completion_tokens,
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
        except Exception as error:
            failed += 1
            print(
                json.dumps({"case": name, "passed": False, "error_type": type(error).__name__}),
                flush=True,
            )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
