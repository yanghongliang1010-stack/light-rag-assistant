#!/usr/bin/env bash
# =============================================================================
# QA Core 模块说明：backend/scripts/preflight.sh
# 模块职责：提供 QA Core 的受控本机启动、配置或运维入口。
# 主要流程：校验环境与权限后执行明确动作，并输出可核对的结果。
# 使用边界：不读取或打印未授权的敏感数据；失败时停止而不接管其他进程。
# =============================================================================

# Pi Agent 融合项目 Phase 0 只读环境检查。
# 本脚本只读取版本和系统资源，不安装依赖、不修改配置、不启动服务。

set -u

BACKEND_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROJECT_ROOT="$(cd "$BACKEND_ROOT/.." && pwd)"
PI_NODE_MIN_VERSION="22.19.0"
PASS_COUNT=0
WARN_COUNT=0
FAIL_COUNT=0

print_header() {
  printf '\n==== %s ====\n' "$1"
}

pass() {
  PASS_COUNT=$((PASS_COUNT + 1))
  printf '[通过] %s\n' "$1"
}

warn() {
  WARN_COUNT=$((WARN_COUNT + 1))
  printf '[风险] %s\n' "$1"
}

fail() {
  FAIL_COUNT=$((FAIL_COUNT + 1))
  printf '[失败] %s\n' "$1"
}

find_executable() {
  executable_name="$1"
  shift

  if command -v "$executable_name" >/dev/null 2>&1; then
    command -v "$executable_name"
    return 0
  fi

  for candidate in "$@"; do
    if [ -x "$candidate" ]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done

  return 1
}

version_at_least() {
  current_version="${1#v}"
  required_version="${2#v}"

  current_major="${current_version%%.*}"
  current_rest="${current_version#*.}"
  current_minor="${current_rest%%.*}"
  current_patch="${current_rest#*.}"
  current_patch="${current_patch%%[^0-9]*}"

  required_major="${required_version%%.*}"
  required_rest="${required_version#*.}"
  required_minor="${required_rest%%.*}"
  required_patch="${required_rest#*.}"
  required_patch="${required_patch%%[^0-9]*}"

  current_minor="${current_minor:-0}"
  current_patch="${current_patch:-0}"
  required_minor="${required_minor:-0}"
  required_patch="${required_patch:-0}"

  if [ "$current_major" -gt "$required_major" ]; then
    return 0
  fi
  if [ "$current_major" -lt "$required_major" ]; then
    return 1
  fi
  if [ "$current_minor" -gt "$required_minor" ]; then
    return 0
  fi
  if [ "$current_minor" -lt "$required_minor" ]; then
    return 1
  fi
  [ "$current_patch" -ge "$required_patch" ]
}

print_header '设备信息'

cpu_arch="$(uname -m 2>/dev/null || true)"
if [ -n "$cpu_arch" ]; then
  pass "CPU 架构：$cpu_arch"
else
  fail '无法读取 CPU 架构。'
fi

if command -v sw_vers >/dev/null 2>&1; then
  macos_name="$(sw_vers -productName 2>/dev/null || true)"
  macos_version="$(sw_vers -productVersion 2>/dev/null || true)"
  macos_build="$(sw_vers -buildVersion 2>/dev/null || true)"
  pass "macOS：$macos_name $macos_version（$macos_build）"
else
  fail '未找到 sw_vers，无法确认 macOS 版本。'
fi

memory_bytes="$(sysctl -n hw.memsize 2>/dev/null || true)"
if [ -n "$memory_bytes" ]; then
  memory_gib="$(awk -v bytes="$memory_bytes" 'BEGIN { printf "%.1f", bytes / 1024 / 1024 / 1024 }')"
  pass "内存容量：${memory_gib} GiB"
elif command -v system_profiler >/dev/null 2>&1; then
  memory_text="$(system_profiler SPHardwareDataType 2>/dev/null | awk -F ': ' '/^[[:space:]]*Memory:/ { print $2; exit }')"
  if [ -n "$memory_text" ]; then
    pass "内存容量：$memory_text"
  else
    warn '无法读取物理内存容量。'
  fi
else
  warn '无法读取物理内存容量。'
fi

disk_line="$(df -Pk "$PROJECT_ROOT" 2>/dev/null | awk 'NR == 2 { print $4 " " $5 }')"
if [ -n "$disk_line" ]; then
  disk_free_kib="${disk_line%% *}"
  disk_used_percent="${disk_line##* }"
  disk_free_gib="$(awk -v kib="$disk_free_kib" 'BEGIN { printf "%.1f", kib / 1024 / 1024 }')"
  if awk -v gib="$disk_free_gib" 'BEGIN { exit !(gib >= 10) }'; then
    pass "项目磁盘剩余：${disk_free_gib} GiB（已使用 ${disk_used_percent}）"
  else
    fail "项目磁盘剩余仅 ${disk_free_gib} GiB（已使用 ${disk_used_percent}），低于 10 GiB 安全线。"
  fi
else
  fail '无法读取项目所在磁盘的剩余空间。'
fi

print_header 'Python 环境'

python_path="$(find_executable python3 \
  /usr/local/bin/python3 \
  /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
  /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 || true)"
if [ -n "$python_path" ]; then
  python_version="$($python_path --version 2>&1 | awk '{print $2}')"
  expected_python="$(tr -d '[:space:]' < "$PROJECT_ROOT/.python-version" 2>/dev/null || true)"
  if [ -n "$expected_python" ] && [ "$python_version" = "$expected_python" ]; then
    pass "Python：$python_version（$python_path，与项目 .python-version 一致）"
  elif [ -n "$expected_python" ]; then
    fail "Python：$python_version（$python_path），项目要求 $expected_python。"
  else
    warn "Python：$python_version（$python_path），项目未声明 .python-version。"
  fi
else
  fail '未找到 Python 3。'
fi

pip_path="$(find_executable pip3 \
  /usr/local/bin/pip3 \
  /Library/Frameworks/Python.framework/Versions/3.12/bin/pip3 \
  /Library/Frameworks/Python.framework/Versions/3.11/bin/pip3 || true)"
if [ -n "$pip_path" ]; then
  pip_version="$($pip_path --version 2>&1 | head -n 1)"
  pass "pip：$pip_version"
else
  fail '未找到 pip3。'
fi

if [ -x "$PROJECT_ROOT/.venv/bin/python" ]; then
  venv_version="$($PROJECT_ROOT/.venv/bin/python --version 2>&1 | awk '{print $2}')"
  pass "项目虚拟环境：.venv（Python $venv_version）"
else
  warn '项目 .venv 不存在；Phase 0 不会自动创建。'
fi

print_header 'Node 与 Pi 环境'

node_path="$(find_executable node /usr/local/bin/node /opt/homebrew/bin/node || true)"
if [ -n "$node_path" ]; then
  node_version="$($node_path --version 2>/dev/null || true)"
  node_arch="$($node_path -p 'process.arch' 2>/dev/null || true)"
  node_platform="$($node_path -p 'process.platform' 2>/dev/null || true)"
  if version_at_least "$node_version" "$PI_NODE_MIN_VERSION"; then
    pass "Node：$node_version（$node_path，满足 Pi 当前最低要求 >= $PI_NODE_MIN_VERSION）"
  else
    fail "Node：$node_version（$node_path），低于 Pi 当前最低要求 $PI_NODE_MIN_VERSION。"
  fi
  printf '        Node 平台：%s / %s\n' "$node_platform" "$node_arch"
else
  fail '未找到 Node.js。'
fi

npm_path="$(find_executable npm /usr/local/bin/npm /opt/homebrew/bin/npm || true)"
if [ -n "$npm_path" ]; then
  npm_version="$($npm_path --version 2>/dev/null || true)"
  pass "npm：$npm_version（$npm_path）"
else
  fail '未找到 npm。'
fi

pi_path="$(find_executable pi \
  "$BACKEND_ROOT/pi-runtime/node_modules/.bin/pi" \
  /usr/local/bin/pi \
  /opt/homebrew/bin/pi || true)"
if [ -n "$pi_path" ]; then
  pi_version="$(PI_OFFLINE=1 "$pi_path" --version 2>&1 | head -n 1 || true)"
  if [ -n "$pi_version" ]; then
    if [ "$pi_path" = "$BACKEND_ROOT/pi-runtime/node_modules/.bin/pi" ]; then
      pass "Pi：$pi_version（项目本地 pi-runtime）"
    else
      pass "Pi：$pi_version（$pi_path）"
    fi
  else
    fail "Pi 可执行文件存在，但无法取得版本（$pi_path）。"
  fi
else
  fail '未找到 Pi CLI；Phase 0 不会自动安装。'
fi

print_header '基础服务与工具'

git_path="$(find_executable git /usr/bin/git /usr/local/bin/git || true)"
if [ -n "$git_path" ]; then
  pass "Git：$($git_path --version 2>/dev/null)（$git_path）"
else
  fail '未找到 Git。'
fi

brew_path="$(find_executable brew /usr/local/bin/brew /opt/homebrew/bin/brew || true)"
if [ -n "$brew_path" ]; then
  pass "Homebrew：$($brew_path --version 2>/dev/null | head -n 1)（$brew_path）"
else
  fail '未找到 Homebrew。'
fi

psql_path="$(find_executable psql \
  /Library/PostgreSQL/16/bin/psql \
  /usr/local/opt/postgresql@16/bin/psql \
  /opt/homebrew/opt/postgresql@16/bin/psql || true)"
if [ -n "$psql_path" ]; then
  pass "PostgreSQL 客户端：$($psql_path --version 2>/dev/null)（$psql_path）"
else
  fail '未找到 psql。'
fi

private_redis_path=""
if [ -n "${QA_CORE_PRIVATE_ROOT:-}" ]; then
  private_redis_path="${QA_CORE_PRIVATE_ROOT%/}/runtime/redis-build/redis-7.4.2/src/redis-server"
fi

redis_path="$(find_executable redis-server \
  /usr/local/opt/redis/bin/redis-server \
  /opt/homebrew/opt/redis/bin/redis-server \
  /usr/local/bin/redis-server \
  /opt/homebrew/bin/redis-server \
  "$private_redis_path" || true)"
if [ -n "$redis_path" ]; then
  redis_version="$($redis_path --version 2>/dev/null | head -n 1)"
  if [ -n "$private_redis_path" ] && [ "$redis_path" = "$private_redis_path" ]; then
    pass "Redis：$redis_version（QA_CORE_PRIVATE_ROOT 私有运行时）"
  else
    pass "Redis：$redis_version（$redis_path）"
  fi
else
  fail '未找到 redis-server；如使用现有私有运行时，请先设置 QA_CORE_PRIVATE_ROOT。'
fi

print_header '检查结果'
printf '通过：%s，风险：%s，失败：%s\n' "$PASS_COUNT" "$WARN_COUNT" "$FAIL_COUNT"

if [ "$FAIL_COUNT" -gt 0 ]; then
  printf '结论：Phase 0 未通过。请先处理失败项，再重新运行 scripts/preflight.sh。\n'
  exit 1
fi

printf '结论：Phase 0 环境检查通过，可以进入下一阶段的方案确认。\n'
