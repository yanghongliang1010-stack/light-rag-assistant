# =============================================================================
# QA Core 模块说明：backend/scripts/run_pi_business_turn.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""受控执行一次 Pi 业务单轮回合（只读工具 + 已批准外发域）。

只在双显式开关、精确 DeepSeek 配置和本机非占位密钥齐备时运行；问题与外发域
由命令行显式给出，外发域仅允许 `uci` 或 `public_synthetic`。回合经 Pi RPC
sidecar 调用 Extension 声明的只读工具（工具结果来自 Python 端已发布数据），
回答正文只输出到本进程标准输出，不落盘、不入日志。运行前需负责人确认问题
文本、数据域与费用边界。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.commerce import CommerceStore, catalog_source_from_environment
from app.pi_rpc_gateway import (
    PiRpcGateway,
    PiRpcGatewayError,
    pi_external_model_config_from_environment,
)
from app.structured_metrics import service_from_environment as metrics_from_environment
from app.tool_registry import create_read_only_tool_registry
from dotenv import load_dotenv


def main() -> int:
    parser = argparse.ArgumentParser(description="执行一次受控 Pi 业务单轮回合。")
    parser.add_argument("--question", required=True, help="回合问题（≤1000 字符）")
    parser.add_argument(
        "--domain",
        required=True,
        choices=("uci", "public_synthetic"),
        help="外发数据域：仅允许 uci 或 public_synthetic",
    )
    arguments = parser.parse_args()

    load_dotenv()
    model_config = pi_external_model_config_from_environment()
    if model_config is None:
        print("回合未执行：需要双显式开关和精确 DeepSeek 模型配置。")
        return 0
    commerce = CommerceStore(Path("data"), catalog_source=catalog_source_from_environment())
    registry = create_read_only_tool_registry(
        commerce=commerce,
        structured_metrics=metrics_from_environment(),
        authorized_rag=None,
    )
    gateway = PiRpcGateway(tool_registry=registry, model_config=model_config)
    try:
        result = gateway.run_business_turn(
            question=arguments.question,
            outbound_domain=arguments.domain,
        )
    except PiRpcGatewayError as error:
        print(json.dumps({"success": False, "error_code": str(error)}, ensure_ascii=False))
        return 1
    finally:
        gateway.close()
    summary = result.turn_summary
    print(
        json.dumps(
            {
                "success": True,
                "provider": result.provider,
                "modelId": result.model_id,
                "outboundDomain": result.outbound_domain,
                "turnSummary": {
                    "state": summary.state,
                    "toolCallCount": summary.tool_call_count,
                    "toolResultCount": summary.tool_result_count,
                    "failedToolCount": summary.failed_tool_count,
                    "toolNames": list(summary.tool_names),
                },
                "replyText": result.reply_text,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
