#!/bin/zsh
# 仅停止由 start_pilot_web.sh 记录的 Pilot Web 进程，不影响公开演示或数据库。

set -euo pipefail

PROJECT_ROOT="${0:A:h:h}"
PYTHON="$PROJECT_ROOT/.venv/bin/python"
LABEL="com.nes-ai.qa-core-pilot-web"
AGENT_PATH="$HOME/Library/LaunchAgents/$LABEL.plist"
USER_DOMAIN="gui/$(id -u)"

if [[ ! -x "$PYTHON" || ! -f "$PROJECT_ROOT/.env" ]]; then
  print -u2 "Pilot 停止未执行：缺少 .venv 或本机 .env。"
  exit 2
fi

read -r PRIVATE_ROOT < <(
  cd "$PROJECT_ROOT"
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
