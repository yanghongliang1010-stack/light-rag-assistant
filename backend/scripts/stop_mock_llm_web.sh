#!/bin/zsh
# =============================================================================
# QA Core 模块说明：backend/scripts/stop_mock_llm_web.sh
# 模块职责：提供 QA Core 的受控本机启动、配置或运维入口。
# 主要流程：校验环境与权限后执行明确动作，并输出可核对的结果。
# 使用边界：不读取或打印未授权的敏感数据；失败时停止而不接管其他进程。
# =============================================================================
# 停止 scripts/start_mock_llm_web.sh 启动的独立 Mock LLM Web。

set -euo pipefail

RUNTIME_DIR="/private/tmp/qa-core-mock-llm-web"
PID_FILE="$RUNTIME_DIR/uvicorn.pid"

if [[ ! -f "$PID_FILE" ]]; then
  print "Mock LLM Web 未运行。"
  exit 0
fi

server_pid="$(<$PID_FILE)"
if [[ "$server_pid" == <-> ]] && kill -0 "$server_pid" 2>/dev/null; then
  kill -TERM "$server_pid"
  print "Mock LLM Web 已停止（PID $server_pid）。"
else
  print "Mock LLM Web 的旧 PID 文件已清理。"
fi
rm -f "$PID_FILE"
