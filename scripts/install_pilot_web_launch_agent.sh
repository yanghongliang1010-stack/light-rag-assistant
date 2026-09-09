#!/bin/zsh
# 安装当前用户的 QA Core Pilot Web LaunchAgent；仅监听 127.0.0.1:8011。

set -euo pipefail

PROJECT_ROOT="${0:A:h:h}"
PYTHON="$PROJECT_ROOT/.venv/bin/python"
LABEL="com.nes-ai.qa-core-pilot-web"
AGENT_PATH="$HOME/Library/LaunchAgents/$LABEL.plist"
USER_DOMAIN="gui/$(id -u)"

if [[ ! -x "$PYTHON" || ! -f "$PROJECT_ROOT/.env" ]]; then
  print -u2 "Pilot LaunchAgent 未安装：缺少 .venv 或本机 .env。"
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

if lsof -nP -iTCP:8011 -sTCP:LISTEN >/dev/null 2>&1; then
  print -u2 "127.0.0.1:8011 已被其他进程占用；不会覆盖或接管。"
  exit 1
fi

RUNTIME_DIR="$PRIVATE_ROOT/runtime/pilot-web"
LOG_ROOT="$PRIVATE_ROOT/logs/pilot-web"
mkdir -p "$RUNTIME_DIR" "$LOG_ROOT"
chmod 700 "$PRIVATE_ROOT/runtime" "$RUNTIME_DIR" "$PRIVATE_ROOT/logs" "$LOG_ROOT"

launchctl bootout "$USER_DOMAIN/$LABEL" 2>/dev/null || true
rm -f "$AGENT_PATH"
/usr/bin/plutil -create xml1 "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :Label string $LABEL" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :ProgramArguments array" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :ProgramArguments:0 string $PYTHON" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :ProgramArguments:1 string -m" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :ProgramArguments:2 string uvicorn" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :ProgramArguments:3 string app.main:app" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :ProgramArguments:4 string --host" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :ProgramArguments:5 string 127.0.0.1" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :ProgramArguments:6 string --port" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :ProgramArguments:7 string 8011" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :WorkingDirectory string $PROJECT_ROOT" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :RunAtLoad bool true" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :KeepAlive bool true" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :ThrottleInterval integer 5" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :ProcessType string Background" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :StandardOutPath string $RUNTIME_DIR/launchd.stdout.log" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :StandardErrorPath string $RUNTIME_DIR/launchd.stderr.log" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :EnvironmentVariables dict" "$AGENT_PATH"
for entry in \
  "QA_CORE_ENV pilot" \
  "QA_CORE_TESTING false" \
  "QA_CORE_ENABLE_WORKER false" \
  "RAG_PROVIDER local" \
  "QA_CORE_LOGGING_ENABLED true" \
  "QA_CORE_LOG_ROOT $LOG_ROOT"; do
  key="${entry%% *}"
  value="${entry#* }"
  /usr/libexec/PlistBuddy -c "Add :EnvironmentVariables:$key string $value" "$AGENT_PATH"
done
/usr/bin/plutil -lint "$AGENT_PATH"
chmod 600 "$AGENT_PATH"
launchctl bootstrap "$USER_DOMAIN" "$AGENT_PATH"
launchctl kickstart -k "$USER_DOMAIN/$LABEL"

for _ in {1..30}; do
  if curl --fail --silent --show-error --connect-timeout 2 --max-time 2 \
    http://127.0.0.1:8011/api/v1/health/live >/dev/null; then
    print "Pilot LaunchAgent 已启动：$LABEL"
    print "打开：http://127.0.0.1:8011/"
    print "停止：zsh scripts/stop_pilot_web.sh"
    exit 0
  fi
  sleep 1
done

print -u2 "Pilot LaunchAgent 已安装但健康检查未通过；请查看私有运行日志。"
exit 1
