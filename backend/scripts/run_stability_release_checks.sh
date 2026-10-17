#!/bin/zsh
# =============================================================================
# QA Core 模块说明：backend/scripts/run_stability_release_checks.sh
# 模块职责：提供 QA Core 的受控本机启动、配置或运维入口。
# 主要流程：校验环境与权限后执行明确动作，并输出可核对的结果。
# 使用边界：不读取或打印未授权的敏感数据；失败时停止而不接管其他进程。
# =============================================================================
# 本地稳定性发布门禁：只使用公开合成数据，不调用外部模型或 Pilot 数据库。

set -euo pipefail

BACKEND_ROOT="${0:A:h:h}"
REPOSITORY_ROOT="${BACKEND_ROOT:h}"
PYTHON="$REPOSITORY_ROOT/.venv/bin/python"

if [[ ! -x "$PYTHON" ]]; then
  print -u2 "未找到项目虚拟环境：$PYTHON"
  exit 2
fi

cd "$BACKEND_ROOT"

export QA_CORE_ENV=test
export QA_CORE_TESTING=true
export QA_CORE_EXTERNAL_AI_ENABLED=false
export QA_CORE_AGENT_RUNTIME=qa_core
export QA_CORE_MULTI_AGENT_ENABLED=false
export QA_CORE_MOCK_SYSTEM_ENABLED=false
export QA_CORE_PILOT_MOCK_TOOLS_ENABLED=false
export QA_CORE_CONVERSATION_CONTEXT_PERSISTENCE_ENABLED=false
export QA_CORE_PI_EXTERNAL_MODEL_ENABLED=false
# 测试进程必须覆盖开发机可能保留的外部商品目录，确保所有模块导入时
# 都使用同一份公开合成夹具；否则 unittest 的导入顺序会让 app.main 提前
# 读取 Pilot/本地环境中的目录来源。
export QA_CORE_CATALOG_SOURCE=bundled
export RAG_PROVIDER=local
export MODEL_PROVIDER=disabled

npm --prefix "$REPOSITORY_ROOT/frontend" test
npm --prefix "$REPOSITORY_ROOT/frontend" run build
"$PYTHON" "$BACKEND_ROOT/scripts/run_public_tests.py"
"$PYTHON" -m ruff format --check "$REPOSITORY_ROOT"
"$PYTHON" -m ruff check "$REPOSITORY_ROOT"
zsh -n scripts/*.sh
# 控制台是 Vue/Vite 构建产物，入口 bundle 使用内容哈希命名；逐个校验实际产出的
# 入口 JS，而不是已经移除的零框架 app.js。
for bundle in app/static/assets/app.*.js; do
  node --check "$bundle"
done
node --check pi-runtime/scripts/rpc-business-turn-gateway.mjs
# 原门禁未启用测试信箱，注册流程会条件跳过。
# npm --prefix "$REPOSITORY_ROOT/frontend" run test:e2e
QA_CORE_BROWSER_TEST_REGISTRATION=true npm --prefix "$REPOSITORY_ROOT/frontend" run test:e2e
git -C "$REPOSITORY_ROOT" diff --check

QA_CORE_MOCK_SYSTEM_ENABLED=true \
QA_CORE_MULTI_AGENT_ENABLED=true \
QA_CORE_AGENT_RUNTIME=supervisor \
"$PYTHON" -m scripts.run_mock_agent_tool_e2e

"$PYTHON" -m benchmarks.run_query_response_cache_load

"$PYTHON" -m benchmarks.run_connector_mock_load

print "稳定性自动门禁通过：前端行为测试、生产构建与桌面浏览器流程、后端回归、静态检查、差异检查、Mock 工具链和并发烟测。"
