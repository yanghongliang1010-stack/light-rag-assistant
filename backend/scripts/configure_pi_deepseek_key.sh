#!/bin/zsh
# =============================================================================
# QA Core 模块说明：backend/scripts/configure_pi_deepseek_key.sh
# 模块职责：提供 QA Core 的受控本机启动、配置或运维入口。
# 主要流程：校验环境与权限后执行明确动作，并输出可核对的结果。
# 使用边界：不读取或打印未授权的敏感数据；失败时停止而不接管其他进程。
# =============================================================================
# 将 DeepSeek 密钥安全写入本机 .env；不显示、记录或提交密钥。

set -euo pipefail
umask 077

backend_root="${0:A:h:h}"
repo_root="${backend_root:h}"
env_file="$repo_root/.env"
temp_file=""

cleanup() {
  if [[ -n "$temp_file" && -f "$temp_file" ]]; then
    rm -f -- "$temp_file"
  fi
}
trap cleanup EXIT

printf '请粘贴 DeepSeek API Key（输入不会显示），然后按 Enter： '
read -r -s deepseek_key
printf '\n'

if [[ -z "$deepseek_key" || "$deepseek_key" == *$'\n'* || "$deepseek_key" == *$'\r'* || "$deepseek_key" == *[[:space:]]* ]]; then
  print -u2 '未写入：请输入不含空格的有效 API Key。'
  exit 1
fi

temp_file="$(mktemp "${env_file}.deepseek.XXXXXX")"
if [[ -f "$env_file" ]]; then
  awk '!/^(QA_CORE_EXTERNAL_AI_ENABLED|QA_CORE_PI_EXTERNAL_MODEL_ENABLED|QA_CORE_PI_MODEL_PROVIDER|QA_CORE_PI_MODEL_ID|DEEPSEEK_API_KEY)=/' "$env_file" > "$temp_file"
fi

{
  print ''
  print '# --- Pi 外部模型（DeepSeek） ---'
  print 'QA_CORE_EXTERNAL_AI_ENABLED=true'
  print 'QA_CORE_PI_EXTERNAL_MODEL_ENABLED=true'
  print 'QA_CORE_PI_MODEL_PROVIDER=deepseek'
  print 'QA_CORE_PI_MODEL_ID=deepseek-v4-flash'
  print -r -- "DEEPSEEK_API_KEY=$deepseek_key"
} >> "$temp_file"

chmod 600 "$temp_file"
mv "$temp_file" "$env_file"
temp_file=""
unset deepseek_key

print '配置已写入本机 .env；密钥未显示，也不会写入 Git。'
