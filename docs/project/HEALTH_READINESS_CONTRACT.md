# QA Core 健康检查与依赖就绪合同

> 状态：`0.2-local-api-verified`（处理器、公开合成回归、静态检查和本机回环 TCP 调用通过）
> 确认日期：2026-08-27
> 适用范围：本机公开演示与未来正式 Pilot 的状态表达边界

## 1. 三类端点

| 端点 | 回答的问题 | 不做什么 |
| --- | --- | --- |
| `GET /api/v1/health` | 兼容公开演示的基础状态与本地 RAG 配置状态 | 不是正式依赖就绪证明 |
| `GET /api/v1/health/live` | 当前 Python 进程是否可以执行健康处理器 | 不读取环境配置、不检查数据库/Redis/Worker/模型 |
| `GET /ready`、`GET /api/v1/health/ready` | 当前环境允许的功能范围是否具备最小前提 | Pilot 只读探测本机回环认证数据库与 Redis；不检查 Worker 心跳、不调用外部 AI |

`live=ok`只说明进程处理器能返回；它不能代替`ready`，更不能代替登录、数据导入或业务问答正确性。

## 2. 当前就绪判定

| `QA_CORE_ENV` | 返回 | 含义 |
| --- | --- | --- |
| `dev`、`test`或缺省值 | `ready` + `public_demo` | 仅公开合成演示链路可运行；数据库与外部 AI不属于该链路的就绪依赖 |
| `pilot` | 认证库与 Redis 探测均可用时`ready` + `pilot_operations`；任一不可用则`not_ready` | 反映当前 Pilot 真实运行单元：登录/问答依赖本机认证库，异步导入依赖本机 Redis 队列；Worker 无跨进程心跳，固定报告`NOT_VERIFIED`，不把"已部署 LaunchAgent"当作存活证明 |
| 其他值 | `not_ready` + `invalid_environment` | 环境名无效，不能推断为开发或 Pilot |

每个组件使用`READY`、`NOT_REQUIRED`、`NOT_VERIFIED`、`NOT_IMPLEMENTED`、`DISABLED_BY_POLICY`或`UNAVAILABLE`状态；语义与 [FAILURE_MATRIX.md](FAILURE_MATRIX.md) 一致。Pilot 的`database=READY`只通过兼容迁移、活动管理员和只读连接检查，不读取账号、会话或业务事实；`redis=READY`只证明本机回环 Redis 在有限超时内响应 PING，不代表消息能正确投递与消费；`worker=NOT_VERIFIED`是诚实的"未证明"状态，不表示 Worker 已死，也不表示导入链路已验证可用。

## 3. 数据与安全边界

- 响应只包含服务名、版本、环境名、功能 profile、组件名、状态和固定原因；不包含连接串、路径、密钥、业务数据、文档内容、问题或缓存值。
- `pilot`下外部 AI固定为`DISABLED_BY_POLICY`；健康检查不会因缺少云端密钥而尝试调用或报告“宕机”。
- Pilot 的 PostgreSQL 与 Redis 探测遵守有限超时合同（见 [RELIABILITY_TIMEOUT_CONTRACT.md](RELIABILITY_TIMEOUT_CONTRACT.md)），连接失败只报告`UNAVAILABLE`，不记录连接串或密钥。Worker 心跳仍未实现，因此 Worker 组件保持`NOT_VERIFIED`；实现心跳后再升级为真实探测。

## 4. 当前证据与后续验证

本次以直接调用处理器的公开合成单元测试覆盖路由注册、存活响应、`test`公开演示就绪、`pilot`未就绪和非法环境未就绪；Phase 1/2 映射复测执行`QA_CORE_TESTING=true .venv/bin/python -m unittest tests.test_api tests.test_agent_runtime -q`，29 项通过。使用临时回环 Uvicorn 服务在`127.0.0.1:8012`实际调用`/health`、`/ready`、`/api/v1/health/live`、`/api/v1/health/ready`和`/api/v1/chat`，均返回 200，随后正常停止。该验证使用公开合成配置，不证明数据库、Redis、Worker、登录、浏览器、Pi Provider、Extension 或 Pilot 业务流程可用。

本合同已为 Pi 专项的 Phase 1/Phase 2 提供基础接口证据。专项下一阶段是 LLM Provider 与运行时接入策略。

2026-09-09 更新：Pilot profile 从`pilot_login_only`演进为`pilot_operations`，加入对本机回环 Redis 的有界 PING 探测（`READY`/`UNAVAILABLE`）；Worker 仍无心跳，固定为`NOT_VERIFIED`。公开合成回归覆盖数据库缺失、Redis 探测成功/失败与整体 ready/not_ready 判定；Pilot `/api/v1/health/ready` 已在真实运行单元上复核（数据库 READY、Redis READY、Worker NOT_VERIFIED）。Redis 探测不代表消息投递/消费正确；Worker 心跳实现后再升级为真实存活探测。
