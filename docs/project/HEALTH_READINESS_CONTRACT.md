# QA Core 健康检查与依赖就绪合同

> 状态：`0.1-verified`（处理器、79 项合成单元测试与静态检查通过；本机受限环境不允许 TCP 端口绑定）
> 确认日期：2026-08-23
> 适用范围：本机公开演示与未来正式 Pilot 的状态表达边界

## 1. 三类端点

| 端点 | 回答的问题 | 不做什么 |
| --- | --- | --- |
| `GET /api/v1/health` | 兼容公开演示的基础状态与本地 RAG 配置状态 | 不是正式依赖就绪证明 |
| `GET /api/v1/health/live` | 当前 Python 进程是否可以执行健康处理器 | 不读取环境配置、不检查数据库/Redis/Worker/模型 |
| `GET /api/v1/health/ready` | 当前环境允许的功能范围是否具备最小前提 | Pilot 只读检查认证数据库；不连接 Redis/Celery、不调用外部 AI |

`live=ok`只说明进程处理器能返回；它不能代替`ready`，更不能代替登录、数据导入或业务问答正确性。

## 2. 当前就绪判定

| `QA_CORE_ENV` | 返回 | 含义 |
| --- | --- | --- |
| `dev`、`test`或缺省值 | `ready` + `public_demo` | 仅公开合成演示链路可运行；数据库与外部 AI不属于该链路的就绪依赖 |
| `pilot` | 认证库可用时`ready` + `pilot_login_only`；否则`not_ready` | 只证明固定本机地址可供既有管理员登录；Redis、Worker、真实导入和正式业务问答仍未启用 |
| 其他值 | `not_ready` + `invalid_environment` | 环境名无效，不能推断为开发或 Pilot |

每个组件使用`READY`、`NOT_REQUIRED`、`NOT_IMPLEMENTED`、`DISABLED_BY_POLICY`或`UNAVAILABLE`状态；语义与 [FAILURE_MATRIX.md](FAILURE_MATRIX.md) 一致。Pilot 的`database=READY`只通过兼容迁移、活动管理员和只读连接检查，不读取账号、会话或业务事实；它不代表 Redis、Worker、真实导入、真实业务问答或受控试运行已经可用。

## 3. 数据与安全边界

- 响应只包含服务名、版本、环境名、功能 profile、组件名、状态和固定原因；不包含连接串、路径、密钥、业务数据、文档内容、问题或缓存值。
- `pilot`下外部 AI固定为`DISABLED_BY_POLICY`；健康检查不会因缺少云端密钥而尝试调用或报告“宕机”。
- 正式数据库连接、Redis ping、Worker 心跳和本地索引检查，必须在相关组件实际实现和单独受控启动后加入；届时每个检查应设置超时、受控错误分类和日志白名单。

## 4. 当前证据与后续验证

本次以直接调用处理器的合成单元测试覆盖路由注册、存活响应、`test`公开演示就绪、`pilot`未就绪和非法环境未就绪；完整自动检查共 79 项通过。曾以`uvicorn app.main:app --host 127.0.0.1 --port 8011`尝试本机回环 TCP 验证，应用启动钩子完成后被当前受限环境以`operation not permitted`拒绝端口绑定，未产生 HTTP 调用成功证据。它不证明数据库、Redis、Worker、登录、浏览器或 Pilot 可用。

下一项建立结构化日志和`request_id`基线；之后再为实际启动的 API 增加本机 TCP 健康验证，并在数据库/队列实现后补充真正的依赖探测与失败演练。
