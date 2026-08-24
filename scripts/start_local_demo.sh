#!/bin/zsh
# 启动公开合成 QA Core 演示，不读取真实数据，也不启动正式 Pilot 依赖。

set -euo pipefail

PROJECT_ROOT="${0:A:h:h}"
PYTHON="$PROJECT_ROOT/.venv/bin/python"
RUNTIME_DIR="$PROJECT_ROOT/runtime/public-demo"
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
    print -u2 "公开演示已在运行（PID $existing_pid）。如需停止，请运行：zsh scripts/stop_local_demo.sh"
    exit 1
  fi
  rm -f "$PID_FILE"
fi

if lsof -nP -iTCP:8010 -sTCP:LISTEN >/dev/null 2>&1; then
  print -u2 "127.0.0.1:8010 已被其他进程占用。为避免误把已有服务当作本次启动，脚本不会接管或停止它。"
  print -u2 "请先用：lsof -nP -iTCP:8010 -sTCP:LISTEN 确认占用进程。"
  exit 1
fi

cd "$PROJECT_ROOT"
nohup env \
  RAG_PROVIDER=local \
  QA_CORE_ENV="${QA_CORE_ENV:-dev}" \
  QA_CORE_EXTERNAL_AI_ENABLED=false \
  QA_CORE_TESTING=false \
  "$PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port 8010 \
  >"$LOG_FILE" 2>&1 < /dev/null &
server_pid=$!
print -r -- "$server_pid" >"$PID_FILE"

for _ in {1..10}; do
  if kill -0 "$server_pid" 2>/dev/null && \
    curl --fail --silent --show-error --connect-timeout 2 --max-time 2 \
    http://127.0.0.1:8010/api/v1/health/live >/dev/null; then
    print "公开合成演示已启动：PID $server_pid"
    print "打开：http://127.0.0.1:8010/"
    print "检查：curl http://127.0.0.1:8010/api/v1/health/live"
    print "停止：zsh scripts/stop_local_demo.sh"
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
