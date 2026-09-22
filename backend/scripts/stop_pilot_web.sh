#!/bin/zsh
# =============================================================================
# QA Core 模块说明：backend/scripts/stop_pilot_web.sh
# 模块职责：提供 QA Core 的受控本机启动、配置或运维入口。
# 主要流程：校验环境与权限后执行明确动作，并输出可核对的结果。
# 使用边界：不读取或打印未授权的敏感数据；失败时停止而不接管其他进程。
# =============================================================================
# 仅停止由 start_pilot_web.sh 记录的 Pilot Web 进程，不影响公开演示或数据库。

set -euo pipefail

BACKEND_ROOT="${0:A:h:h}"
REPOSITORY_ROOT="${BACKEND_ROOT:h}"
PYTHON="$REPOSITORY_ROOT/.venv/bin/python"
LABEL="com.nes-ai.qa-core-pilot-web"
AGENT_PATH="$HOME/Library/LaunchAgents/$LABEL.plist"
USER_DOMAIN="gui/$(id -u)"

if [[ ! -x "$PYTHON" || ! -f "$REPOSITORY_ROOT/.env" ]]; then
  print -u2 "Pilot 停止未执行：缺少 .venv 或本机 .env。"
  exit 2
fi

read -r PRIVATE_ROOT < <(
  cd "$BACKEND_ROOT"
  "$PYTHON" - <<'PY'
import os
from pathlib import Path

from app.settings import load_dotenv

load_dotenv()
print(Path(os.getenv("QA_CORE_PRIVATE_ROOT", "")).expanduser().resolve())
PY
)
PID_FILE="$PRIVATE_ROOT/runtime/pilot-web/uvicorn.pid"

if [[ -f "$AGENT_PATH" ]]; then
  launchctl bootout "$USER_DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$AGENT_PATH"
  print "Pilot LaunchAgent 已停止并移除。"
  exit 0
fi

if [[ ! -f "$PID_FILE" ]]; then
  print "没有由此脚本记录的 Pilot Web 进程。"
  exit 0
fi

server_pid="$(<$PID_FILE)"
if [[ "$server_pid" == <-> ]] && kill -0 "$server_pid" 2>/dev/null; then
  kill -TERM "$server_pid"
  for _ in {1..10}; do
    kill -0 "$server_pid" 2>/dev/null || break
    sleep 1
  done
fi
rm -f "$PID_FILE"
print "Pilot Web 已停止。"
