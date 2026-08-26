# Pi Agent Phase 1/Phase 2 基线映射

> 状态：`verified-local-api`
> 完成日期：2026-08-27
> 范围：复用 QA Core 既有项目骨架与 FastAPI 基础 API；不接入 Provider、Pi RPC、Extension 或业务工具。

## 1. 结论

QA Core 已具备专项规范的 Phase 1（项目骨架）和 Phase 2（FastAPI 基础 API）所需主结构。本次只补充`GET /ready`兼容入口，使基础入口与`PI_AGENT_PROJECT.md`一致，并保持现有版本化接口不变。

```text
浏览器 / API Client
        |
        v
FastAPI app.main
  |- GET /health                 进程基础状态
  |- GET /ready                  当前配置的依赖就绪摘要
  |- GET /api/v1/health/live     明确的进程存活状态
  |- GET /api/v1/health/ready    明确的依赖就绪状态
  `- POST /api/v1/chat           受控问答入口
        |
        v
AgentRuntimeAdapter
  `- FallbackRuntimeAdapter (qa_core 默认运行时)
        |
        v
现有规则路由、受控指标、授权知识库与证据边界
```

## 2. Phase 1：项目骨架映射

| 专项要求 | QA Core 位置 | 当前结论 |
| --- | --- | --- |
| Python API 入口 | `app/main.py` | 已存在单一 FastAPI 应用与统一异常/请求中间件 |
| 业务运行时边界 | `app/agent_runtime.py` | 已存在稳定的运行时接口，默认使用`qa_core` |
| 配置与环境 | `app/settings.py`、`.env.example`、`docs/project/ENVIRONMENT_CONTRACT.md` | 已有 dev/test/pilot 的边界与安全默认值 |
| 健康与依赖状态 | `app/readiness.py`、`docs/project/HEALTH_READINESS_CONTRACT.md` | 已区分存活与就绪，不把可选依赖当作核心依赖 |
| 自动测试 | `tests/`、`tests/test_api.py`、`tests/test_agent_runtime.py` | 使用公开合成数据，不读取私有数据 |
| Pi Node 运行时 | `pi-runtime/` | 已固定 Pi 0.84.3，独立于 Python 依赖 |

## 3. Phase 2：基础 API 映射

| 专项接口 | QA Core 接口 | 语义 |
| --- | --- | --- |
| `GET /health` | `GET /health` | 返回基础服务状态，不证明业务依赖完整可用 |
| `GET /ready` | `GET /ready`与`GET /api/v1/health/ready` | 返回当前环境下必需与可选依赖的状态摘要 |
| `POST /api/v1/chat` | `POST /api/v1/chat` | 通过运行时适配器进入受控问答，并返回运行时、路由、来源与证据字段 |

所有接口均由 HTTP 中间件生成`X-Request-ID`和`X-Correlation-ID`。`/ready`只复用既有就绪处理器，不建立新的数据库、Redis、Pi 或模型连接。

## 4. 本阶段验证

- `QA_CORE_TESTING=true .venv/bin/python -m unittest tests.test_api tests.test_agent_runtime -q`
- `ruff check app/main.py tests/test_api.py app/agent_runtime.py`
- `ruff format --check app/main.py tests/test_api.py app/agent_runtime.py`
- 临时回环 Uvicorn 服务上的 TCP 调用：`/health`、`/ready`、`/api/v1/health/live`、`/api/v1/health/ready`和`/api/v1/chat`

结果：29 项自动测试通过；Ruff 静态检查和格式检查通过；五个本机回环端点均返回 200，临时服务随后正常停止。自动测试使用公开合成配置。TCP 验证只调用本机回环地址，未读取私有数据、未调用模型、未启动 Pi Provider、未加载 Extension。

## 5. 明确不在本阶段的内容

- LLM Provider 与真实模型调用
- `PiRpcGateway`、Pi 进程常驻监督和 Extension
- Tool Registry、任意 SQL、数据库写操作与业务写动作
- Redis、Worker、向量检索、Rerank、Docker 与部署变更

下一阶段应先按专项规范选择并实现 LLM Provider 抽象与运行时接入策略；在那之前，默认`qa_core`运行时继续保持不变。
