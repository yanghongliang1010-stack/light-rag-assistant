# QA Core Python 与依赖锁定策略

> 状态：`0.1-verified`（Git 忽略的隔离环境已按锁定清单安装；自动检查通过，未启动正式依赖服务）
> 确认日期：2026-08-23
> 适用范围：当前 Mac 的 QA Core `dev`、`test`、`pilot` 环境

## 1. 固定结论

- 项目解释器固定为 **CPython 3.12.0**。根目录 [`.python-version`](../../.python-version) 是给版本管理工具和人工检查使用的单一版本声明。
- `requirements.txt` 是唯一安装入口，只包含对 `requirements.lock` 的引用。
- `requirements.lock` 固定 QA Core 的**直接应用依赖**到精确版本；其中既包括当前公开演示使用的 HTTP/RAG 依赖，也包括已在架构中选定、但尚未实现的 PostgreSQL、Alembic、Argon2id、Celery 和 Redis 客户端依赖。
- 已在 Git 忽略的`.venv`使用 CPython 3.12.0 安装锁定清单，`pip check`无冲突，Ruff、导入与合成单元测试通过；仍未连接数据库、Redis、Celery 或外部 AI，不能把依赖安装写成正式服务可运行。

## 2. 文件职责

| 文件 | 职责 | 不代表什么 |
| --- | --- | --- |
| `.python-version` | 固定开发、测试与 Pilot 使用的 CPython 补丁版本 | 不会自动下载或切换 Python |
| `requirements.txt` | 未来 `pip install -r` 的稳定入口 | 不包含私有索引、密钥或运行配置 |
| `requirements.lock` | QA Core 直接依赖的精确版本清单 | 不是已安装环境，也不是带哈希的全传递依赖产物 |

## 3. 当前直接依赖边界

| 类别 | 包 | 为什么需要 | 当前实现状态 |
| --- | --- | --- |
| API | `fastapi`、`uvicorn`、`python-multipart` | 公开演示的 HTTP API 与上传解析 | 已在隔离环境安装；处理器/单测通过，TCP 端口未获受限环境许可 |
| 本地 RAG 演示 | `tiktoken`、`certifi` | 现有文本处理与证书包依赖 | 已在隔离环境安装；合成测试通过，未调用云端 |
| 数据库与迁移 | `SQLAlchemy`、`alembic`、`psycopg[binary]` | 已选 PostgreSQL 16、线性迁移和应用数据库访问 | 尚未写模型、迁移或连接数据库 |
| 认证 | `argon2-cffi` | 管理员密码使用 Argon2id 哈希 | 已在隔离环境安装；合成迁移/哈希/初始化测试通过，未创建真实账号或登录功能 |
| 异步导入 | `celery`、`redis` | 已选导入长任务队列与缓存客户端 | 尚未配置 broker、Worker、缓存或服务 |
| 代码质量 | `ruff`、`httpx` | 格式/基础静态检查，以及进程内 ASGI HTTP 回归测试 | Ruff 与 httpx 已在隔离环境安装；ASGI 回归已通过 |

外部 LLM、Embedding、Rerank、云数据库、云队列、云日志和通知 SDK 不进入锁定清单：当前 DataCo `pilot` 策略明确禁用它们，不能因为“可能以后需要”而把外部调用能力带进主环境。

## 4. 安装与验证顺序（后续任务才执行）

1. 在 Python 3.12.0 下新建隔离虚拟环境；不得复用未知来源的全局环境，也不得让 `test` 继承 `pilot` 的 `.env`。
2. 运行 `python -m pip install -r requirements.txt`，保存安装解析结果和 `python -m pip freeze` 到**不含秘密**的受控验证记录。
3. 运行下一任务建立的格式检查、静态检查和合成数据单元测试；测试不得读取 DataCo 私有数据或发起网络调用。
4. 只有安装、导入检查和相应自动测试都通过，才可以报告“依赖环境已验证”。数据库、Redis、Worker 与浏览器工作流仍要分别验证。

## 5. 升级纪律

- 任意版本升级、新增包、删除包或 extras 变化，必须先说明业务用途、影响组件和回滚方式，再修改 `requirements.lock`。
- 更新后必须在新的隔离环境中重新安装，并用后续建立的自动检查验证；仅编辑版本号不能称为升级成功。
- 一旦首次安装验证完成，应从该受控环境导出完整传递依赖和适用于目标 macOS/Python 的哈希清单；在此之前不得把当前文件称为“供应链可复现的最终锁文件”。
- `ruff`已由代码质量任务选型并纳入锁定范围；其他测试/CI 工具新增时仍须先说明用途、影响和验证方式。

## 6. 前端构建依赖的独立边界

控制台前端（`frontend/`，Vue 3 + Vite）的构建依赖**不进入** `requirements.lock`：

| 类别 | 位置 | 说明 |
| --- | --- | --- |
| 运行时 | 无 | 构建产物已提交到 `app/static/`，Pilot 与演示环境不需要 Node |
| 构建期 | `frontend/package.json` + `frontend/package-lock.json` | 仅 `vue`、`@vitejs/plugin-vue`、`vite` 三个直接依赖 |
| 版本锁定 | `package-lock.json` 提交入库 | 锁定到精确版本，与 Python 侧同一纪律 |

- 新增或升级前端依赖同样适用 §5：先说明业务用途、影响组件与回滚方式，再改 `package.json`；
  升级后必须重新构建并让 `tests/test_web_ui.py` 与全量回归通过。
- 构建产物属于交付物：只改源码不重新构建（或反之）视为不一致交付。
- 前端不得引入任何运行时 CDN 或第三方接口地址；该约束由
  `tests/test_web_ui.py::test_console_is_self_contained_without_external_origins` 断言。

## 7. 与环境合同的关系

依赖版本不会覆盖 [`ENVIRONMENT_CONTRACT.md`](ENVIRONMENT_CONTRACT.md) 的安全规则：`test` 不读私有根、不联网；`pilot` 仅监听 `127.0.0.1`，禁用外部 AI；真实连接串、密码和密钥只存在于未提交的本机配置中。依赖清单中出现 PostgreSQL/Redis 客户端不等于允许连接非本机服务。
