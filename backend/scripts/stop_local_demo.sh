#!/bin/zsh
# =============================================================================
# QA Core 模块说明：backend/scripts/stop_local_demo.sh
# 模块职责：提供 QA Core 的受控本机启动、配置或运维入口。
# 主要流程：校验环境与权限后执行明确动作，并输出可核对的结果。
# 使用边界：不读取或打印未授权的敏感数据；失败时停止而不接管其他进程。
# =============================================================================
# 仅停止由 start_local_demo.sh 记录的公开合成演示进程。

set -euo pipefail

BACKEND_ROOT="${0:A:h:h}"
REPOSITORY_ROOT="${BACKEND_ROOT:h}"
PID_FILE="$REPOSITORY_ROOT/runtime/public-demo/uvicorn.pid"

if [[ ! -f "$PID_FILE" ]]; then
  print "没有记录到正在运行的公开演示。"
  exit 0
fi

server_pid="$(<"$PID_FILE")"
if [[ "$server_pid" != <-> ]] || ! kill -0 "$server_pid" 2>/dev/null; then
  rm -f "$PID_FILE"
  print "记录的演示进程已经停止；已清理过期 PID 文件。"
  exit 0
fi

command_line="$(ps -p "$server_pid" -o command=)"
if [[ "$command_line" != *"uvicorn app.main:app"* ]]; then
  print -u2 "PID $server_pid 不像本项目的 Uvicorn 进程，拒绝停止。请手工核对后处理。"
  exit 1
fi

kill -TERM "$server_pid"
for _ in {1..10}; do
  if ! kill -0 "$server_pid" 2>/dev/null; then
    rm -f "$PID_FILE"
    print "公开合成演示已停止。"
    exit 0
  fi
  sleep 1
done

print -u2 "已发送停止信号，但进程尚未退出；未强制终止。请查看 runtime/public-demo/uvicorn.log。"
exit 1
