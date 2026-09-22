#!/bin/zsh
# =============================================================================
# QA Core 模块说明：backend/scripts/start_mock_llm_web.sh
# 模块职责：提供 QA Core 的受控本机启动、配置或运维入口。
# 主要流程：校验环境与权限后执行明确动作，并输出可核对的结果。
# 使用边界：不读取或打印未授权的敏感数据；失败时停止而不接管其他进程。
# =============================================================================
# 启动仅供手动体验的真实 LLM + 本地 Mock Web；不读取 Pilot 数据。

set -euo pipefail

BACKEND_ROOT="${0:A:h:h}"
REPOSITORY_ROOT="${BACKEND_ROOT:h}"
PYTHON="$REPOSITORY_ROOT/.venv/bin/python"
PORT="${QA_CORE_MOCK_WEB_PORT:-8012}"
RUNTIME_DIR="/private/tmp/qa-core-mock-llm-web"
PID_FILE="$RUNTIME_DIR/uvicorn.pid"
LOG_FILE="$RUNTIME_DIR/uvicorn.log"

if [[ ! -x "$PYTHON" ]]; then
  print -u2 "Mock Web 未启动：缺少项目 .venv。"
  exit 2
fi

cd "$BACKEND_ROOT"

if [[ -f "$PID_FILE" ]]; then
  existing_pid="$(<$PID_FILE)"
  if [[ "$existing_pid" == <-> ]] && kill -0 "$existing_pid" 2>/dev/null; then
    print -u2 "Mock LLM Web 已在运行（PID $existing_pid）。"
    exit 1
  fi
  rm -f "$PID_FILE"
fi

if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  print -u2 "127.0.0.1:$PORT 已被占用；脚本不会接管或停止它。"
  exit 1
fi

read -r DEEPSEEK_API_KEY < <(
  "$PYTHON" -c '
from pathlib import Path

for line in Path("../.env").read_text(encoding="utf-8").splitlines():
    candidate = line.strip()
    if candidate.startswith("DEEPSEEK_API_KEY="):
        print(candidate.split("=", maxsplit=1)[1].strip().strip("\"").strip("\x27"))
        break
'
)
if [[ -z "${DEEPSEEK_API_KEY:-}" || "$DEEPSEEK_API_KEY" == *"replace_with"* || "$DEEPSEEK_API_KEY" == *"your_key"* ]]; then
  print -u2 "Mock Web 未启动：本机 .env 中没有可用的 DEEPSEEK_API_KEY。"
  exit 2
fi

mkdir -p "$RUNTIME_DIR"
chmod 700 "$RUNTIME_DIR"

nohup env \
  QA_CORE_ENV=test \
  QA_CORE_TESTING=true \
  QA_CORE_MOCK_SYSTEM_ENABLED=true \
  QA_CORE_AGENT_RUNTIME=pi \
  QA_CORE_MULTI_AGENT_ENABLED=false \
  QA_CORE_EXTERNAL_AI_ENABLED=true \
  QA_CORE_PI_EXTERNAL_MODEL_ENABLED=true \
  QA_CORE_PI_MODEL_PROVIDER=deepseek \
  QA_CORE_PI_MODEL_ID=deepseek-v4-flash \
  RAG_PROVIDER=local \
  MODEL_PROVIDER=disabled \
  DEEPSEEK_API_KEY="$DEEPSEEK_API_KEY" \
  "$PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" \
  >"$LOG_FILE" 2>&1 < /dev/null &
server_pid=$!
print -r -- "$server_pid" >"$PID_FILE"
chmod 600 "$PID_FILE" "$LOG_FILE"

for _ in {1..20}; do
  if kill -0 "$server_pid" 2>/dev/null && \
    curl --fail --silent --show-error --connect-timeout 2 --max-time 2 \
    "http://127.0.0.1:$PORT/api/v1/health/live" >/dev/null; then
    print "Mock LLM Web 已启动：http://127.0.0.1:$PORT/"
    print "说明：每次提问会调用 DeepSeek；所有工具数据均为公开合成 Mock。"
    print "停止：zsh backend/scripts/stop_mock_llm_web.sh"
    exit 0
  fi
  sleep 1
done

if kill -0 "$server_pid" 2>/dev/null; then
  kill -TERM "$server_pid" 2>/dev/null || true
fi
wait "$server_pid" 2>/dev/null || true
rm -f "$PID_FILE"
print -u2 "Mock LLM Web 启动失败；日志：$LOG_FILE"
exit 1
