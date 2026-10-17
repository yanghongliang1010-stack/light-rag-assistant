#!/bin/zsh
# =============================================================================
# QA Core 模块说明：backend/scripts/install_pilot_web_launch_agent.sh
# 模块职责：提供 QA Core 的受控本机启动、配置或运维入口。
# 主要流程：校验环境与权限后执行明确动作，并输出可核对的结果。
# 使用边界：不读取或打印未授权的敏感数据；失败时停止而不接管其他进程。
# =============================================================================
# 安装当前用户的 QA Core Pilot Web LaunchAgent；仅监听 127.0.0.1:8011。

set -euo pipefail

BACKEND_ROOT="${0:A:h:h}"
REPOSITORY_ROOT="${BACKEND_ROOT:h}"
PYTHON="$REPOSITORY_ROOT/.venv/bin/python"
LABEL="com.nes-ai.qa-core-pilot-web"
AGENT_PATH="$HOME/Library/LaunchAgents/$LABEL.plist"
USER_DOMAIN="gui/$(id -u)"

wait_for_agent_unloaded() {
  for _ in {1..50}; do
    if ! launchctl print "$USER_DOMAIN/$LABEL" >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.1
  done
  print -u2 "Pilot Web 旧 LaunchAgent 未能在限定时间内退出。"
  return 1
}

if [[ ! -x "$PYTHON" || ! -f "$REPOSITORY_ROOT/.env" ]]; then
  print -u2 "Pilot LaunchAgent 未安装：缺少 .venv 或本机 .env。"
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

# 先停止同名服务，允许重复执行安装脚本完成受控升级；随后仍拒绝接管其他进程。
launchctl bootout "$USER_DOMAIN/$LABEL" 2>/dev/null || true
wait_for_agent_unloaded
for _ in {1..20}; do
  if ! lsof -nP -iTCP:8011 -sTCP:LISTEN >/dev/null 2>&1; then
    break
  fi
  sleep 0.1
done
if lsof -nP -iTCP:8011 -sTCP:LISTEN >/dev/null 2>&1; then
  print -u2 "127.0.0.1:8011 已被其他进程占用；不会覆盖或接管。"
  exit 1
fi

RUNTIME_DIR="$PRIVATE_ROOT/runtime/pilot-web"
LOG_ROOT="$PRIVATE_ROOT/logs/pilot-web"
mkdir -p "$RUNTIME_DIR" "$LOG_ROOT"
chmod 700 "$PRIVATE_ROOT/runtime" "$RUNTIME_DIR" "$PRIVATE_ROOT/logs" "$LOG_ROOT"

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
/usr/libexec/PlistBuddy -c "Add :WorkingDirectory string $BACKEND_ROOT" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :RunAtLoad bool true" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :KeepAlive bool true" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :ThrottleInterval integer 5" "$AGENT_PATH"
# 原Web被按后台批处理节流：
# /usr/libexec/PlistBuddy -c "Add :ProcessType string Background" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :ProcessType string Interactive" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :StandardOutPath string $RUNTIME_DIR/launchd.stdout.log" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :StandardErrorPath string $RUNTIME_DIR/launchd.stderr.log" "$AGENT_PATH"
/usr/libexec/PlistBuddy -c "Add :EnvironmentVariables dict" "$AGENT_PATH"
for entry in \
  "QA_CORE_ENV pilot" \
  "QA_CORE_TESTING false" \
  "QA_CORE_MULTI_AGENT_ENABLED true" \
  "QA_CORE_MULTI_AGENT_RECORDING_ENABLED true" \
  "QA_CORE_CONVERSATION_CONTEXT_PERSISTENCE_ENABLED true" \
  "QA_CORE_PILOT_MOCK_TOOLS_ENABLED true" \
  "QA_CORE_AGENT_RUNTIME pi" \
  "QA_CORE_EXTERNAL_AI_ENABLED true" \
  "QA_CORE_PI_EXTERNAL_MODEL_ENABLED true" \
  "QA_CORE_PI_MODEL_PROVIDER deepseek" \
  "QA_CORE_PI_MODEL_ID deepseek-v4-flash" \
  "QA_CORE_PI_TURN_TIMEOUT_SECONDS 35" \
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

for _ in {1..45}; do
  if curl --fail --silent --connect-timeout 2 --max-time 2 \
    http://127.0.0.1:8011/api/v1/health/live >/dev/null 2>&1; then
    print "Pilot LaunchAgent 已启动：$LABEL"
    print "打开：http://127.0.0.1:8011/"
    print "停止：zsh backend/scripts/stop_pilot_web.sh"
    exit 0
  fi
  sleep 1
done

print -u2 "Pilot LaunchAgent 已安装但健康检查未通过；请查看私有运行日志。"
exit 1
