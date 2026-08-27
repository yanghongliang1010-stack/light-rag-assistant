#!/bin/zsh
# 将 DeepSeek 密钥安全写入本机 .env；不显示、记录或提交密钥。

set -euo pipefail
umask 077

repo_root="${0:A:h:h}"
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
