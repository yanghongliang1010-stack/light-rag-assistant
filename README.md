# QA Core

QA Core 是一个仅在本机回环地址运行的运营问答工作台。它把经过授权的知识库、公开合成业务数据、受控导入与只读 Agent 能力放在同一套可验证流程中；确定性业务数字来自受控数据和规则，不由模型猜测。

当前代码的运行范围、验证等级和待办以 [STATUS.md](STATUS.md)、[TASKS.md](TASKS.md) 和 [PROJECT_RULES.md](PROJECT_RULES.md) 为准。

## 当前能力

| 模块 | 可用范围 |
| --- | --- |
| 运营问答 | 受控路由、确定性指标、授权 RAG、来源说明与风险拒答。 |
| 知识库 | 文本、父子块和说明块切分；可配置块大小与衔接；本地索引与 MD5 重复拦截。 |
| 数据导入 | CSV 预检、异步任务、幂等、Checkpoint、原子发布；手动文件与非敏感外部连接计划。 |
| 多 Agent | 固定工作流、版本化 Agent、最小只读工具、轨迹和公开合成评测。 |
| Web 控制台 | Vue 3 工作台，包含问答、资料、知识库、导入、任务、智能体、监控、反馈和个人中心。 |

## 代码结构

```text
frontend/     Vue 3 + Vite 源码
backend/      FastAPI、迁移、测试、脚本、公开合成夹具与 Pi 本地运行时
docs/         当前架构、运行、数据治理、开发与验证说明
```

前端执行 `npm run build` 后输出到 `backend/app/static/`，由 FastAPI 同源提供；运行时不需要 Node。

## 本机公开合成演示

仅使用公开合成夹具，不读取 Pilot 私有数据、不调用外部模型：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
zsh backend/scripts/start_local_demo.sh
```

打开 `http://127.0.0.1:8010/`，健康检查为：

```bash
curl http://127.0.0.1:8010/api/v1/health/live
```

停止演示：`zsh backend/scripts/stop_local_demo.sh`。8011 是受控 Pilot 的本机端口；其私有配置、数据授权和浏览器验收不属于公开演示。

## 开发与验证

```bash
# 完整公开合成回归
cd backend && ../.venv/bin/python -m unittest discover -s tests -q

# 构建控制台静态资源
cd frontend && npm run build
```

更多说明见：[架构](docs/ARCHITECTURE.md)、[运行](docs/OPERATIONS.md)、[数据治理](docs/DATA_GOVERNANCE.md)、[开发](docs/DEVELOPMENT.md)、[验证记录](docs/VALIDATION.md)。

## 安全边界

- 不开放公网或局域网访问，不接入未批准的 OAuth、第三方 Connector 或实时数据流。
- 真实业务数据、授权资料正文、密钥和私有运行状态不进入仓库，也不发送到外部服务。
- 外部连接器页面只保存非敏感接入计划；它不是已授权、已连接或可读取数据的声明。
- 测试和公开演示只使用公开合成样例；构建、测试与健康检查不能替代浏览器或真实数据验收。
