#!/bin/zsh
# =============================================================================
# QA Core 模块说明：backend/scripts/install_pilot_import_runtime.sh
# 模块职责：提供 QA Core 的受控本机启动、配置或运维入口。
# 主要流程：校验环境与权限后执行明确动作，并输出可核对的结果。
# 使用边界：不读取或打印未授权的敏感数据；失败时停止而不接管其他进程。
# =============================================================================
# 安装 QA Core 本机 Pilot 的 Redis 与 Worker；仅绑定回环地址。

set -euo pipefail

BACKEND_ROOT="${0:A:h:h}"
REPOSITORY_ROOT="${BACKEND_ROOT:h}"
PYTHON="$REPOSITORY_ROOT/.venv/bin/python"
LABEL_REDIS="com.nes-ai.qa-core-pilot-redis"
LABEL_WORKER="com.nes-ai.qa-core-pilot-worker"
LABEL_WEB="com.nes-ai.qa-core-pilot-web"
USER_DOMAIN="gui/$(id -u)"
REDIS_PORT="16379"

wait_for_agent_unloaded() {
  local label="$1"
  for _ in {1..50}; do
    if ! launchctl print "$USER_DOMAIN/$label" >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.1
  done
  print -u2 "$label 未能在限定时间内退出。"
  return 1
}

if [[ ! -x "$PYTHON" || ! -f "$REPOSITORY_ROOT/.env" ]]; then
  print -u2 "Pilot 导入运行时未安装：缺少 .venv 或本机 .env。"
  exit 2
fi

read -r PRIVATE_ROOT REDIS_SERVER < <(
  cd "$BACKEND_ROOT"
  "$PYTHON" - <<'PY'
import os
from pathlib import Path

from app.settings import load_dotenv

load_dotenv()
if os.getenv("QA_CORE_ENV", "").strip().lower() != "pilot":
    raise SystemExit("PILOT_ENVIRONMENT_REQUIRED")
private_root = Path(os.getenv("QA_CORE_PRIVATE_ROOT", "")).expanduser().resolve()
redis_server = private_root / "runtime" / "redis-build" / "redis-7.4.2" / "src" / "redis-server"
if not private_root.is_dir() or private_root.stat().st_mode & 0o077:
    raise SystemExit("PILOT_PRIVATE_ROOT_PERMISSION_INVALID")
if not redis_server.is_file() or not os.access(redis_server, os.X_OK):
    raise SystemExit("PILOT_REDIS_BINARY_MISSING")
if Path("../.env").stat().st_mode & 0o077:
    raise SystemExit("PILOT_ENV_FILE_PERMISSION_INVALID")
print(private_root, redis_server)
PY
)

RUNTIME_ROOT="$PRIVATE_ROOT/runtime/pilot-import"
REDIS_ROOT="$RUNTIME_ROOT/redis"
WORKER_ROOT="$RUNTIME_ROOT/worker"
REDIS_CONFIG="$REDIS_ROOT/redis.conf"
mkdir -p "$REDIS_ROOT" "$WORKER_ROOT"
chmod 700 "$RUNTIME_ROOT" "$REDIS_ROOT" "$WORKER_ROOT"

cat > "$REDIS_CONFIG" <<EOF
bind 127.0.0.1
port $REDIS_PORT
protected-mode yes
daemonize no
dir $REDIS_ROOT
dbfilename ""
appendonly no
save ""
pidfile $REDIS_ROOT/redis.pid
logfile ""
EOF
chmod 600 "$REDIS_CONFIG"

cd "$BACKEND_ROOT"
"$PYTHON" - <<'PY'
from pathlib import Path

path = Path('../.env')
lines = path.read_text(encoding='utf-8').splitlines()
updates = {
    'QA_CORE_REDIS_URL': 'redis://127.0.0.1:16379/0',
    'QA_CORE_ENABLE_WORKER': 'true',
}
seen = set()
output = []
for line in lines:
    key = line.split('=', 1)[0].strip() if '=' in line else ''
    if key in updates:
        output.append(f'{key}={updates[key]}')
        seen.add(key)
    else:
        output.append(line)
for key, value in updates.items():
    if key not in seen:
        output.append(f'{key}={value}')
path.write_text('\n'.join(output).rstrip() + '\n', encoding='utf-8')
path.chmod(0o600)
PY

install_agent() {
  local label="$1"
  local stdout_path="$2"
  local stderr_path="$3"
  shift 3
  local agent_path="$HOME/Library/LaunchAgents/$label.plist"
  launchctl bootout "$USER_DOMAIN/$label" 2>/dev/null || true
  wait_for_agent_unloaded "$label"
  rm -f "$agent_path"
  /usr/bin/plutil -create xml1 "$agent_path"
  /usr/libexec/PlistBuddy -c "Add :Label string $label" "$agent_path"
  /usr/libexec/PlistBuddy -c "Add :ProgramArguments array" "$agent_path"
  local index=0 argument
  for argument in "$@"; do
    /usr/libexec/PlistBuddy -c "Add :ProgramArguments:$index string $argument" "$agent_path"
    index=$((index + 1))
  done
  /usr/libexec/PlistBuddy -c "Add :WorkingDirectory string $BACKEND_ROOT" "$agent_path"
  /usr/libexec/PlistBuddy -c "Add :RunAtLoad bool true" "$agent_path"
  /usr/libexec/PlistBuddy -c "Add :KeepAlive bool true" "$agent_path"
  /usr/libexec/PlistBuddy -c "Add :ThrottleInterval integer 5" "$agent_path"
  # 原来所有进程一律为 Background；用户交互的 HTTP 服务需要及时响应。
  # /usr/libexec/PlistBuddy -c "Add :ProcessType string Background" "$agent_path"
  # 原只让Web使用Interactive：if [[ "$label" == "$LABEL_WEB" ]]; then
  # Redis与Worker是交互链路的必要依赖，Background在本机负载下会节流并失去心跳。
  if [[ "$label" == "$LABEL_WEB" || "$label" == "$LABEL_REDIS" || "$label" == "$LABEL_WORKER" ]]; then
    /usr/libexec/PlistBuddy -c "Add :ProcessType string Interactive" "$agent_path"
  else
    /usr/libexec/PlistBuddy -c "Add :ProcessType string Background" "$agent_path"
  fi
  /usr/libexec/PlistBuddy -c "Add :StandardOutPath string $stdout_path" "$agent_path"
  /usr/libexec/PlistBuddy -c "Add :StandardErrorPath string $stderr_path" "$agent_path"
  /usr/libexec/PlistBuddy -c "Add :EnvironmentVariables dict" "$agent_path"
  for entry in \
    "QA_CORE_ENV pilot" \
    "QA_CORE_EXTERNAL_AI_ENABLED false" \
    "QA_CORE_TESTING false" \
    "QA_CORE_ENABLE_WORKER true" \
    "QA_CORE_REDIS_URL redis://127.0.0.1:$REDIS_PORT/0" \
    "RAG_PROVIDER local" \
    "QA_CORE_LOGGING_ENABLED true" \
    "QA_CORE_LOG_ROOT $PRIVATE_ROOT/logs/pilot-import"; do
    local key="${entry%% *}"
    local value="${entry#* }"
    /usr/libexec/PlistBuddy -c "Add :EnvironmentVariables:$key string $value" "$agent_path"
  done
  /usr/bin/plutil -lint "$agent_path"
  chmod 600 "$agent_path"
  launchctl bootstrap "$USER_DOMAIN" "$agent_path"
  launchctl kickstart -k "$USER_DOMAIN/$label"
}

install_agent "$LABEL_REDIS" "$REDIS_ROOT/launchd.stdout.log" "$REDIS_ROOT/launchd.stderr.log" "$REDIS_SERVER" "$REDIS_CONFIG"
install_agent "$LABEL_WORKER" "$WORKER_ROOT/launchd.stdout.log" "$WORKER_ROOT/launchd.stderr.log" "$PYTHON" -m celery -A app.celery_worker:celery_app worker -B -Q qa_core.ingestion --concurrency=1 --loglevel=INFO --hostname=qa-core-pilot@%h

# 登录服务已存在时，仅替换其导入开关；不会改变地址、账号或数据库配置。
WEB_AGENT_PATH="$HOME/Library/LaunchAgents/$LABEL_WEB.plist"
if [[ -f "$WEB_AGENT_PATH" ]]; then
  launchctl bootout "$USER_DOMAIN/$LABEL_WEB" 2>/dev/null || true
  wait_for_agent_unloaded "$LABEL_WEB"
  /usr/libexec/PlistBuddy -c "Delete :EnvironmentVariables:QA_CORE_ENABLE_WORKER" "$WEB_AGENT_PATH" 2>/dev/null || true
  /usr/libexec/PlistBuddy -c "Delete :EnvironmentVariables:QA_CORE_REDIS_URL" "$WEB_AGENT_PATH" 2>/dev/null || true
  /usr/libexec/PlistBuddy -c "Add :EnvironmentVariables:QA_CORE_ENABLE_WORKER string true" "$WEB_AGENT_PATH"
  /usr/libexec/PlistBuddy -c "Add :EnvironmentVariables:QA_CORE_REDIS_URL string redis://127.0.0.1:$REDIS_PORT/0" "$WEB_AGENT_PATH"
  /usr/bin/plutil -lint "$WEB_AGENT_PATH"
  chmod 600 "$WEB_AGENT_PATH"
  launchctl bootstrap "$USER_DOMAIN" "$WEB_AGENT_PATH"
  launchctl kickstart -k "$USER_DOMAIN/$LABEL_WEB"
fi

for _ in {1..15}; do
  if "$PYTHON" - <<'PY'
import os
import redis
from app.settings import load_dotenv

load_dotenv()
client = redis.Redis.from_url(os.environ['QA_CORE_REDIS_URL'], socket_connect_timeout=2, socket_timeout=2)
client.ping()
PY
  then
    print "Pilot Redis 与 Worker LaunchAgent 已安装。"
    print "Redis：127.0.0.1:$REDIS_PORT（仅回环）"
    print "Worker 队列：qa_core.ingestion"
    exit 0
  fi
  sleep 1
done

print -u2 "Pilot 导入运行时安装后 Redis 存活检查失败；请查看私有运行日志。"
exit 1
