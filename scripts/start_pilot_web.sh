#!/bin/zsh
# 启动仅本机的 QA Core Pilot Web/API；不导入数据、不启动 Worker。

set -euo pipefail

PROJECT_ROOT="${0:A:h:h}"
PYTHON="$PROJECT_ROOT/.venv/bin/python"
PORT="8011"

if [[ ! -x "$PYTHON" || ! -f "$PROJECT_ROOT/.env" ]]; then
  print -u2 "Pilot 启动未执行：缺少 .venv 或本机 .env。"
  exit 2
fi

read -r PRIVATE_ROOT < <(
  cd "$PROJECT_ROOT"
  "$PYTHON" - <<'PY'
import os
from pathlib import Path

from app.settings import load_dotenv

load_dotenv()
if os.getenv("QA_CORE_ENV", "").strip().lower() != "pilot":
    raise SystemExit("PILOT_ENVIRONMENT_REQUIRED")
if os.getenv("QA_CORE_EXTERNAL_AI_ENABLED", "false").strip().lower() == "true":
    from app.settings import get_mixed_model_settings

    settings = get_mixed_model_settings()
    if settings["MODEL_RUNTIME_MODE"] != "EXTERNAL_MODEL_APPROVED":
        raise SystemExit("PILOT_EXTERNAL_AI_CONFIGURATION_INVALID")
root = Path(os.getenv("QA_CORE_PRIVATE_ROOT", "")).expanduser().resolve()
if not root.is_dir() or root.stat().st_mode & 0o077:
    raise SystemExit("PILOT_PRIVATE_ROOT_PERMISSION_INVALID")
if Path(".env").stat().st_mode & 0o077:
    raise SystemExit("PILOT_ENV_FILE_PERMISSION_INVALID")
print(root)
PY
)

RUNTIME_DIR="$PRIVATE_ROOT/runtime/pilot-web"
PID_FILE="$RUNTIME_DIR/uvicorn.pid"
LOG_FILE="$RUNTIME_DIR/uvicorn.log"
mkdir -p "$RUNTIME_DIR"
chmod 700 "$PRIVATE_ROOT/runtime" "$RUNTIME_DIR"

if [[ -f "$PID_FILE" ]]; then
  existing_pid="$(<$PID_FILE)"
  if [[ "$existing_pid" == <-> ]] && kill -0 "$existing_pid" 2>/dev/null; then
    print -u2 "Pilot Web 已在运行（PID $existing_pid）。"
    exit 1
  fi
  rm -f "$PID_FILE"
fi

if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  print -u2 "127.0.0.1:$PORT 已被其他进程占用；脚本不会接管或停止它。"
  exit 1
fi

cd "$PROJECT_ROOT"
nohup env \
  QA_CORE_ENV=pilot \
  QA_CORE_TESTING=false \
  RAG_PROVIDER=local \
  QA_CORE_LOGGING_ENABLED=true \
  QA_CORE_LOG_ROOT="$PRIVATE_ROOT/logs/pilot-web" \
  "$PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" \
  >"$LOG_FILE" 2>&1 < /dev/null &
server_pid=$!
print -r -- "$server_pid" >"$PID_FILE"
chmod 600 "$PID_FILE" "$LOG_FILE"

for _ in {1..30}; do
  if kill -0 "$server_pid" 2>/dev/null && \
    curl --fail --silent --show-error --connect-timeout 2 --max-time 2 \
    "http://127.0.0.1:$PORT/api/v1/health/live" >/dev/null; then
    print "Pilot Web 已启动：PID $server_pid"
    print "打开：http://127.0.0.1:$PORT/"
    print "检查：curl http://127.0.0.1:$PORT/api/v1/health/live"
    print "停止：zsh scripts/stop_pilot_web.sh"
    exit 0
  fi
  sleep 1
done

if kill -0 "$server_pid" 2>/dev/null; then
  kill -TERM "$server_pid" 2>/dev/null || true
fi
wait "$server_pid" 2>/dev/null || true
rm -f "$PID_FILE"
print -u2 "Pilot Web 启动失败；受控日志位于私有运行区。"
exit 1
