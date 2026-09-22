# =============================================================================
# QA Core 模块说明：backend/scripts/run_pi_synthetic_model_probe.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""受控执行一次公开合成 Pi 单轮模型调用验证。

只在双显式开关、精确 Provider/模型和本机非占位密钥齐备时运行；向 DeepSeek
发送固定内部提示词（无业务问题、无会话历史、无工具），输出只包含安全聚合摘要，
不保存或打印提示词、模型正文、密钥与错误原文。运行前需负责人确认费用边界。
"""

from __future__ import annotations

import json
import sys

from app.pi_rpc_gateway import (
    PiRpcGateway,
    PiRpcGatewayError,
    pi_external_model_config_from_environment,
)
from app.pi_turn_trace import PiTurnSummary
from dotenv import load_dotenv


def main() -> int:
    load_dotenv()
    model_config = pi_external_model_config_from_environment()
    if model_config is None:
        print("模型探针未启用：需要双显式开关和精确 DeepSeek 模型配置。")
        return 0
    gateway = PiRpcGateway(model_config=model_config)
    try:
        gateway.model_preflight()
        probe = gateway.probe_public_synthetic_model()
    except PiRpcGatewayError as error:
        print(json.dumps({"success": False, "error_code": str(error)}, ensure_ascii=False))
        return 1
    finally:
        gateway.close()
    summary: PiTurnSummary = probe.turn_summary
    print(
        json.dumps(
            {
                "success": True,
                "provider": probe.provider,
                "modelId": probe.model_id,
                "responseConfirmed": probe.response_confirmed,
                "turnSummary": {
                    "state": summary.state,
                    "toolCallCount": summary.tool_call_count,
                    "toolResultCount": summary.tool_result_count,
                    "failedToolCount": summary.failed_tool_count,
                    "toolNames": list(summary.tool_names),
                },
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
