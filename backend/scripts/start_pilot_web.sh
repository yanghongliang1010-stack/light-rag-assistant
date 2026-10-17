#!/bin/zsh
# =============================================================================
# QA Core 模块说明：backend/scripts/start_pilot_web.sh
# 模块职责：提供 QA Core 的受控本机启动、配置或运维入口。
# 主要流程：校验环境与权限后执行明确动作，并输出可核对的结果。
# 使用边界：不读取或打印未授权的敏感数据；失败时停止而不接管其他进程。
# =============================================================================
# 启动仅本机的 QA Core Pilot Web/API；不导入数据、不启动 Worker。

set -euo pipefail

BACKEND_ROOT="${0:A:h:h}"
REPOSITORY_ROOT="${BACKEND_ROOT:h}"
PYTHON="$REPOSITORY_ROOT/.venv/bin/python"
PORT="8011"

if [[ ! -x "$PYTHON" || ! -f "$REPOSITORY_ROOT/.env" ]]; then
  print -u2 "Pilot 启动未执行：缺少 .venv 或本机 .env。"
  exit 2
fi

read -r PRIVATE_ROOT < <(
  cd "$BACKEND_ROOT"
  "$PYTHON" - <<'PY'
import os
from pathlib import Path

from app.settings import load_dotenv

load_dotenv()
if os.getenv("QA_CORE_ENV", "").strip().lower() != "pilot":
    raise SystemExit("PILOT_ENVIRONMENT_REQUIRED")
if not os.getenv("QA_CORE_DATABASE_URL", "").strip():
    raise SystemExit("PILOT_DATABASE_URL_REQUIRED_FOR_AUTH")
os.environ.update(
    {
        "QA_CORE_AGENT_RUNTIME": "pi",
        "QA_CORE_EXTERNAL_AI_ENABLED": "true",
        "QA_CORE_PI_EXTERNAL_MODEL_ENABLED": "true",
        "QA_CORE_PI_MODEL_PROVIDER": "deepseek",
        "QA_CORE_PI_MODEL_ID": "deepseek-v4-flash",
    }
)
from app.pi_rpc_gateway import pi_external_model_config_from_environment

if pi_external_model_config_from_environment() is None:
    raise SystemExit("PILOT_PI_MODEL_CONFIGURATION_INVALID")
root = Path(os.getenv("QA_CORE_PRIVATE_ROOT", "")).expanduser().resolve()
if not root.is_dir() or root.stat().st_mode & 0o077:
    raise SystemExit("PILOT_PRIVATE_ROOT_PERMISSION_INVALID")
if Path("../.env").stat().st_mode & 0o077:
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

cd "$BACKEND_ROOT"
nohup env \
  QA_CORE_ENV=pilot \
  QA_CORE_TESTING=false \
  QA_CORE_MULTI_AGENT_ENABLED=true \
  QA_CORE_MULTI_AGENT_RECORDING_ENABLED=true \
  QA_CORE_CONVERSATION_CONTEXT_PERSISTENCE_ENABLED=true \
  QA_CORE_PILOT_MOCK_TOOLS_ENABLED=true \
  QA_CORE_AGENT_RUNTIME=pi \
  QA_CORE_EXTERNAL_AI_ENABLED=true \
  QA_CORE_PI_EXTERNAL_MODEL_ENABLED=true \
  QA_CORE_PI_MODEL_PROVIDER=deepseek \
  QA_CORE_PI_MODEL_ID=deepseek-v4-flash \
  QA_CORE_PI_TURN_TIMEOUT_SECONDS=35 \
  RAG_PROVIDER=local \
  QA_CORE_LOGGING_ENABLED=true \
  QA_CORE_LOG_ROOT="$PRIVATE_ROOT/logs/pilot-web" \
  "$PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" \
  >"$LOG_FILE" 2>&1 < /dev/null &
server_pid=$!
print -r -- "$server_pid" >"$PID_FILE"
chmod 600 "$PID_FILE" "$LOG_FILE"

for _ in {1..45}; do
  if kill -0 "$server_pid" 2>/dev/null && \
    curl --fail --silent --connect-timeout 2 --max-time 2 \
    "http://127.0.0.1:$PORT/api/v1/health/ready" >/dev/null 2>&1; then
    print "Pilot Web 已启动：PID $server_pid"
    print "打开：http://127.0.0.1:$PORT/"
    print "检查：curl http://127.0.0.1:$PORT/api/v1/health/ready"
    print "停止：zsh backend/scripts/stop_pilot_web.sh"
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
