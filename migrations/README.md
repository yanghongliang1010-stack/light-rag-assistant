# QA Core migrations

此目录保存 QA Core 的 Alembic 迁移源文件。当前线性 head 为`0009_current_published_version_guard`：它在认证、导入批次、候选数据版本、Checkpoint、有限重试与失败隔离之上，限制未退役的正式版本唯一，并禁止非正式版本带有发布时间；不写入真实账号或私有数据。

- 正式数据库为 PostgreSQL 16；完整规则见 [`../docs/project/MIGRATION_ADMIN_BOOTSTRAP.md`](../docs/project/MIGRATION_ADMIN_BOOTSTRAP.md)。
- 迁移必须先在合成测试库验证；真实 Pilot 数据库迁移需要单独授权、迁移前备份和发布门禁。
- 不在本目录写入连接串、真实数据、密码、Token、私有路径或备份文件。
- `alembic.ini`不保存数据库地址；本机受控命令必须通过`QA_CORE_DATABASE_URL`提供连接配置。
