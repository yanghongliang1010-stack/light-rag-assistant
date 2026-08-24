# QA Core 数据库迁移与管理员初始化合同

> 状态：`0.2-implemented`（认证基础迁移、Argon2id 哈希和管理员 CLI 已实现并通过合成 SQLite 验证；未连接 PostgreSQL、未创建真实管理员）
> 确认日期：2026-08-24
> 适用范围：PostgreSQL 16、本机单负责人、仅`127.0.0.1`

## 1. 结论

正式数据库变更统一使用 **Alembic** 迁移链，运行时数据访问使用 SQLAlchemy Core/ORM 和 PostgreSQL 驱动；具体版本见 [`DEPENDENCY_POLICY.md`](DEPENDENCY_POLICY.md) 与根目录`requirements.lock`，并已在隔离环境安装。禁止在真实运行库手工建表、改列、补约束或执行来源不明的 SQL。

第一版管理员没有注册页面、默认密码、环境变量密码或自动创建逻辑。管理员只能由受控本机命令在已迁移的空库中**显式预置一次**；密码通过终端隐藏输入读取，使用 Argon2id 哈希后才入库。入口已实现为`qa_core_admin.py`，但当前没有任何账号。

## 2. 迁移骨架与命名规则

仓库当前使用以下受控结构：

```text
alembic.ini                         # 只引用环境变量，不保存连接串
migrations/
├── env.py                          # 只从 QA_CORE_DATABASE_URL 读取连接配置
├── script.py.mako
├── README.md                       # 本目录的运行边界
└── versions/
    └── 0001_auth_foundation.py     # 仅 app_user 身份基础
scripts/
└── qa_core_admin.py                # 显式管理员初始化命令
```

每个迁移必须满足：

1. 只有一个线性 head；revision 文件名为`NNNN_简短英文动作.py`，不允许临时分支 head；
2. `upgrade()`和`downgrade()`都必须说明其安全性。涉及已发布事实、审计记录或真实数据的迁移默认只允许前向兼容，不在活动库执行破坏性 downgrade；
3. 迁移只包含结构、约束、索引与受控静态元数据，绝不包含真实数据、管理员密码、`.env`内容、私有文件路径或外部服务调用；
4. 生成/审查迁移后先在全新**合成测试库**验证`upgrade head`，再验证版本检查与必要的安全失败路径；真实 Pilot 数据库迁移前必须符合 [DEPLOYMENT_PLAN.md](DEPLOYMENT_PLAN.md) 的备份与发布门禁；
5. 迁移历史表、数据库和转储均属私有运行数据，不进入 Git；Git 只保存迁移源文件。

## 3. 初始认证迁移的固定范围

首个 revision `0001_auth_foundation`只实现 [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) 中的`app_user`身份表，不额外引入会话、业务事实、库存、退款、成本、分润、售后、直播场次、向量、订单写操作或多租户表。后续核心表由新的线性 revision 实现，不能在当前认证迁移中补写。

| 结构组 | 初始迁移包含的表 |
| --- | --- |
| 本次认证基础 | `app_user` |
| 后续单独迁移 | `auth_session`、导入/版本、业务事实、知识版本、问答与反馈表 |

本次迁移必须创建`app_user`的 UUID 主键、规范化登录名唯一约束、非空密码哈希和账号状态检查约束；尤其应保证：

- `app_user.login_name`唯一，`password_hash`非空，账号状态受约束；

迁移必须以 PostgreSQL 事务执行；若任一约束/索引创建失败，整个 revision 失败，不产生半迁移状态。`alembic current`与`alembic heads`未来只记录 revision 标识，不输出数据库 URL、私有路径或密码。

## 4. 管理员初始化方式

当前命令接口为以下本机交互式形式：

```text
qa-core-admin init --environment pilot --login-name <负责人登录名> --confirm-create-admin
```

它不能由 Web、Worker、导入文件、队列消息、环境模板或自动启动服务触发。实现遵守：

1. 仅允许`pilot`环境，且配置门禁已通过：`QA_CORE_ENV=pilot`、仅回环数据库地址、测试模式关闭、外部 AI 禁用；
2. 先确认数据库已处于`alembic head`，再检查`app_user`是否为空；库未迁移、已有任意用户、环境不符或参数缺少确认标志时退出非零，不写入任何数据；
3. 登录名从命令参数读取并做长度/字符/规范化校验；命令输出只返回成功/失败与受控原因，不回显密码、连接串、私有路径或密码哈希；
4. 密码只使用`getpass`从当前受控终端两次输入；不得接受 CLI 参数、stdin 管道、环境变量、文件或日志中的密码；
5. 使用 Argon2id 生成强哈希，事务内插入唯一的`app_user(login_name, password_hash, account_state=active)`；提交失败则整体回滚；
6. 命令完成后只允许输出“管理员已预置”的受控结果。实际登录、会话、限速、Cookie 和浏览器流程仍属于后续阶段 5，不得因此宣称已具备登录能力。

管理员停用/重置不是本任务范围。未来若需要重置，必须是单独的本机受控流程：保留审计、撤销既有会话、要求显式确认，且不得删除历史执行或导入记录。

## 5. 实施与验证顺序

| 顺序 | 未来动作 | 最低验证 | 当前状态 |
| ---: | --- | --- | --- |
| 1 | 锁定 Python、Alembic、SQLAlchemy、PostgreSQL 驱动和 Argon2id 依赖 | 版本/哈希和安装说明审计 | 已完成 |
| 2 | 创建 Alembic 配置、元数据和认证基础 revision | 合成测试库`upgrade head`与约束检查 | 已完成 |
| 3 | 实现管理员 CLI | 合成测试库：空库成功、重复初始化、弱输入失败；非 Pilot/错误确认由 CLI 守卫 | 已完成；未连接 Pilot |
| 4 | 本机安装 PostgreSQL 后执行开发库迁移 | `current/head`一致、结构检查、无真实数据 | 未实施 |
| 5 | Pilot 迁移与管理员预置 | 迁移前备份、显式确认、浏览器登录另行验证 | 未实施，需单独授权 |

## 6. 当前边界与下一项

本次已创建`alembic.ini`、认证元数据、`0001_auth_foundation`、Argon2id 哈希与受控管理员 CLI，并在临时合成 SQLite 库运行迁移与自动测试。没有连接 PostgreSQL、创建真实数据库/账号/密码/会话、读取真实数据或启动正式 Pilot 服务。

详细操作与当前限制见 [ADMIN_BOOTSTRAP_RUNBOOK.md](ADMIN_BOOTSTRAP_RUNBOOK.md)。下一项仅继续阶段 5 的登录能力，不因此推断真实 Pilot 已可用。
