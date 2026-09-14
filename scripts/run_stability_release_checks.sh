#!/bin/zsh
# 本地稳定性发布门禁：只使用公开合成数据，不调用外部模型或 Pilot 数据库。

set -euo pipefail

PROJECT_ROOT="${0:A:h:h}"
PYTHON="$PROJECT_ROOT/.venv/bin/python"

if [[ ! -x "$PYTHON" ]]; then
  print -u2 "未找到项目虚拟环境：$PYTHON"
  exit 2
fi

cd "$PROJECT_ROOT"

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

"$PYTHON" -m unittest discover -s tests -q
"$PYTHON" -m ruff format --check .
"$PYTHON" -m ruff check .
zsh -n scripts/*.sh
node --check app/static/app.js
node --check pi-runtime/scripts/rpc-business-turn-gateway.mjs
git diff --check

QA_CORE_MOCK_SYSTEM_ENABLED=true \
QA_CORE_MULTI_AGENT_ENABLED=true \
QA_CORE_AGENT_RUNTIME=supervisor \
"$PYTHON" -m scripts.run_mock_agent_tool_e2e

"$PYTHON" -m benchmarks.run_connector_mock_load

print "稳定性自动门禁通过：单元/集成回归、静态检查、前端语法、差异检查、Mock 工具链烟测。"
