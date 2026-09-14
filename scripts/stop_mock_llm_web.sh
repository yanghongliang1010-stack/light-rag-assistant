#!/bin/zsh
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
