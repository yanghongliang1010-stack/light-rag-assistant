# QA Core migrations

迁移由仓库根目录的 `alembic.ini` 管理；从根目录运行
`./.venv/bin/python -m alembic upgrade head`。

此目录保存 QA Core 的 Alembic 迁移源文件。当前线性 head 为`0035_import_connector_drafts`：它在认证、导入批次、授权知识库、父子块与本地稀疏向量索引之上，增加受控手动库存快照与非敏感连接草稿表；不写入真实账号、正文、凭据或私有数据。

- 正式数据库为 PostgreSQL 16；完整规则见 [`../docs/project/MIGRATION_ADMIN_BOOTSTRAP.md`](../docs/project/MIGRATION_ADMIN_BOOTSTRAP.md)。
- 迁移必须先在合成测试库验证；真实 Pilot 数据库迁移需要单独授权、迁移前备份和发布门禁。
- 不在本目录写入连接串、真实数据、密码、Token、私有路径或备份文件。
- `alembic.ini`不保存数据库地址；本机受控命令必须通过`QA_CORE_DATABASE_URL`提供连接配置。
