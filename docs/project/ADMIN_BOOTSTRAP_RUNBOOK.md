# QA Core 管理员预置运行手册

> 状态：`0.1-implemented`（迁移、Argon2id 哈希和受控 CLI 已通过合成库自动测试；未连接 Pilot 数据库、未创建真实账号）
> 确认日期：2026-08-24
> 范围：当前 Mac、唯一负责人、仅本机回环 PostgreSQL

## 1. 账号边界

第一版不提供注册 API、注册页面、默认账号、环境变量密码或自动创建逻辑。`PUBLIC_REGISTRATION_ENABLED=false`，当前 API 路由没有`/register`入口。

管理员只能在正式 Pilot 数据库已迁移、且`app_user`为空时，通过本机受控终端命令创建一次。密码只由终端隐藏输入两次，使用 Argon2id 哈希后写入`password_hash`；命令不会回显密码、哈希、连接串或私有路径。

## 2. 创建前条件

以下条件缺一不可：

- 已由单独授权的流程创建本机回环 PostgreSQL，并执行`alembic upgrade head`；
- `QA_CORE_ENV=pilot`、`QA_CORE_TESTING=false`、`QA_CORE_EXTERNAL_AI_ENABLED=false`；
- `QA_CORE_DATABASE_URL`使用`postgresql+psycopg`且主机为`127.0.0.1`或`::1`；
- `app_user`为空，且数据库版本处于包含认证基础的当前线性 head（当前为`0011_correlation_ids`）。

当前项目没有配置上述 Pilot 数据库，因此不要执行创建命令，也不要把密码写进`.env`或命令行。

## 3. 未来受控创建命令

前提全部满足且获得单独授权后，在项目根目录运行：

```bash
.venv/bin/python scripts/qa_core_admin.py init \
  --environment pilot \
  --login-name owner.admin \
  --confirm-create-admin
```

脚本随后会两次提示输入密码。成功时只输出“管理员已预置”；已存在任意账号、迁移版本不匹配、非 Pilot、测试模式、外部 AI 开启、非回环数据库或确认参数缺失时，都会拒绝且不写入数据。

## 4. 当前验证边界

合成 SQLite 临时库自动验证了：迁移可应用、迁移版本可识别、登录名规则、Argon2id 哈希、初始空表创建成功、重复初始化被拒绝，以及公开注册路由不存在。

合成库还验证了登录、退出、会话过期和连续失败 5 次后的 15 分钟临时锁定；服务端只保存会话令牌摘要。HTTP 登录、Cookie 和浏览器页面仍未连接真实 Pilot 数据库。

这不代表已经连接 PostgreSQL、创建真实管理员、开放浏览器页面或完成 Pilot。真实管理员创建、数据库配置和密码输入必须由项目负责人另行明确授权。
