#!/bin/zsh
# =============================================================================
# QA Core 模块说明：backend/scripts/configure_qa_core_deepseek_llm.sh
# 模块职责：提供 QA Core 的受控本机启动、配置或运维入口。
# 主要流程：校验环境与权限后执行明确动作，并输出可核对的结果。
# 使用边界：不读取或打印未授权的敏感数据；失败时停止而不接管其他进程。
# =============================================================================
# 复用本机已有 DeepSeek Key 配置 QA Core 的受控混合分析 API；不显示或记录密钥。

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

if [[ ! -f "$env_file" ]]; then
  print -u2 '未写入：缺少本机 .env。请先使用 configure_pi_deepseek_key.sh 写入 DeepSeek Key。'
  exit 2
fi

deepseek_key="$(awk -F= '$1 == "DEEPSEEK_API_KEY" { print substr($0, index($0, "=") + 1); exit }' "$env_file")"
if [[ -z "$deepseek_key" || "$deepseek_key" == *$'\n'* || "$deepseek_key" == *$'\r'* || "$deepseek_key" == *[[:space:]]* ]]; then
  print -u2 '未写入：本机 .env 中没有可用的 DEEPSEEK_API_KEY。'
  exit 2
fi

temp_file="$(mktemp "${env_file}.qa-core-deepseek.XXXXXX")"
awk '!/^(QA_CORE_EXTERNAL_AI_ENABLED|QA_CORE_EXTERNAL_AI_PROVIDER|LLM_BASE_URL|LLM_API_KEY|LLM_MODEL|LLM_TIMEOUT_SECONDS|LLM_MAX_RETRIES|LLM_MAX_OUTPUT_TOKENS)=/' "$env_file" > "$temp_file"

{
  print ''
  print '# --- QA Core 受控混合分析（DeepSeek） ---'
  print 'QA_CORE_EXTERNAL_AI_ENABLED=true'
  print 'QA_CORE_EXTERNAL_AI_PROVIDER=deepseek'
  print 'LLM_BASE_URL=https://api.deepseek.com/chat/completions'
  print -r -- "LLM_API_KEY=$deepseek_key"
  print 'LLM_MODEL=deepseek-v4-flash'
  print 'LLM_TIMEOUT_SECONDS=30'
  print 'LLM_MAX_RETRIES=0'
  print 'LLM_MAX_OUTPUT_TOKENS=512'
} >> "$temp_file"

chmod 600 "$temp_file"
mv "$temp_file" "$env_file"
temp_file=""
unset deepseek_key

print 'QA Core DeepSeek 混合分析配置已写入本机 .env；密钥未显示，也不会写入 Git。'
