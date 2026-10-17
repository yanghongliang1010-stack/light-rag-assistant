#!/bin/zsh
# =============================================================================
# QA Core 模块说明：backend/scripts/start_local_demo.sh
# 模块职责：提供 QA Core 的受控本机启动、配置或运维入口。
# 主要流程：校验环境与权限后执行明确动作，并输出可核对的结果。
# 使用边界：不读取或打印未授权的敏感数据；失败时停止而不接管其他进程。
# =============================================================================
# 启动公开合成 QA Core 演示，不读取真实数据，也不启动正式 Pilot 依赖。

set -euo pipefail

BACKEND_ROOT="${0:A:h:h}"
REPOSITORY_ROOT="${BACKEND_ROOT:h}"
PYTHON="$REPOSITORY_ROOT/.venv/bin/python"
RUNTIME_DIR="$REPOSITORY_ROOT/runtime/public-demo"
PID_FILE="$RUNTIME_DIR/uvicorn.pid"
LOG_FILE="$RUNTIME_DIR/uvicorn.log"

if [[ ! -x "$PYTHON" ]]; then
  print -u2 "未找到 .venv。请先运行：python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt"
  exit 1
fi

mkdir -p "$RUNTIME_DIR"

if [[ -f "$PID_FILE" ]]; then
  existing_pid="$(<"$PID_FILE")"
  if [[ "$existing_pid" == <-> ]] && kill -0 "$existing_pid" 2>/dev/null; then
    print -u2 "公开演示已在运行（PID $existing_pid）。如需停止，请运行：zsh backend/scripts/stop_local_demo.sh"
    exit 1
  fi
  rm -f "$PID_FILE"
fi

if lsof -nP -iTCP:8010 -sTCP:LISTEN >/dev/null 2>&1; then
  print -u2 "127.0.0.1:8010 已被其他进程占用。为避免误把已有服务当作本次启动，脚本不会接管或停止它。"
  print -u2 "请先用：lsof -nP -iTCP:8010 -sTCP:LISTEN 确认占用进程。"
  exit 1
fi

cd "$BACKEND_ROOT"
nohup env \
  RAG_PROVIDER=local \
  MODEL_PROVIDER=disabled \
  QA_CORE_ENV=dev \
  QA_CORE_EXTERNAL_AI_ENABLED=false \
  QA_CORE_TESTING=false \
  QA_CORE_MOCK_SYSTEM_ENABLED=true \
  QA_CORE_MOCK_LOGIN_REQUIRED=true \
  QA_CORE_DATABASE_URL= \
  QA_CORE_KNOWLEDGE_RAG_ENABLED=false \
  QA_CORE_METRIC_SOURCE_SYSTEM= \
  QA_CORE_EXECUTION_RECORDING_ENABLED=false \
  QA_CORE_REDIS_URL= \
  QA_CORE_ENABLE_WORKER=false \
  QA_CORE_PILOT_MOCK_TOOLS_ENABLED=false \
  QA_CORE_PI_EXTERNAL_MODEL_ENABLED=false \
  QA_CORE_AGENT_RUNTIME=qa_core \
  QA_CORE_MULTI_AGENT_ENABLED=false \
  QA_CORE_MULTI_AGENT_RECORDING_ENABLED=false \
  QA_CORE_CONVERSATION_CONTEXT_PERSISTENCE_ENABLED=false \
  QA_CORE_CATALOG_SOURCE=bundled \
  "$PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port 8010 \
  >"$LOG_FILE" 2>&1 < /dev/null &
server_pid=$!
print -r -- "$server_pid" >"$PID_FILE"

# 原10秒冷启动门禁在同时运行浏览器回归时会提前结束仍在导入的进程。
# for _ in {1..10}; do
for _ in {1..30}; do
  if kill -0 "$server_pid" 2>/dev/null && \
    curl --fail --silent --show-error --connect-timeout 2 --max-time 2 \
    http://127.0.0.1:8010/api/v1/health/live >/dev/null; then
    print "公开合成演示已启动：PID $server_pid"
    print "打开：http://127.0.0.1:8010/"
    print "检查：curl http://127.0.0.1:8010/api/v1/health/live"
    print "停止：zsh backend/scripts/stop_local_demo.sh"
    print "日志：runtime/public-demo/uvicorn.log"
    exit 0
  fi
  sleep 1
done

if kill -0 "$server_pid" 2>/dev/null; then
  kill -TERM "$server_pid" 2>/dev/null || true
fi
wait "$server_pid" 2>/dev/null || true
rm -f "$PID_FILE"
print -u2 "启动失败：本机存活端点不可访问。请查看：runtime/public-demo/uvicorn.log"
exit 1
