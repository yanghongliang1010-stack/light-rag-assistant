# Pilot 数据库与知识索引备份合同

执行前必须停止写入口和 Worker；创建备份不会自动停止服务或修改业务数据。

```bash
.venv/bin/python scripts/create_pilot_backup.py --environment pilot --confirm-create-backup
```

脚本只允许 `QA_CORE_ENV=pilot`、回环 PostgreSQL 及仓库外的 `QA_CORE_PRIVATE_ROOT`。外部模型开关不会被备份脚本读取为调用指令，备份也不会向模型发送数据；它先确认可用磁盘空间、数据库迁移记录与本机 `pg_dump`/`pg_restore`，再在私有 `backups/` 下创建唯一备份目录。

每个备份包含：

- `database.dump.aesgcm`：PostgreSQL custom 格式逻辑备份的 AES-256-GCM 流式密文。每台 Mac 的独立随机密钥仅保存在登录钥匙串服务`qa-core-backup-key-v1`，不写入磁盘、参数、日志或清单；脚本验证`pg_dump`成功完成，并在不落地明文的情况下完成一次 AES-GCM 认证解密流。
- `manifest.json`：备份 ID、时间、迁移版本、密文大小、SHA-256、密钥服务标识与验证结果。
- 当前知识索引未配置或授权，清单固定记录 `not_configured_no_authorized_index`，不伪造空索引归档。未来配置知识索引前，必须先补充同等的流式加密归档实现；当前脚本会明确拒绝已配置索引，绝不写出明文归档。

备份目录权限为 `0700`，文件为 `0600`。清单不包含绝对路径、数据库连接串、密码、Cookie、原始问题、业务明细或索引正文；数据库连接串只以 SHA-256 指纹记录。若钥匙串、磁盘空间、工具、数据库元数据、导出、AES-GCM 解密或归档验证任一项失败，脚本报告受控失败并不把本次视为有效备份。

PostgreSQL custom 归档的目录读取需要可随机访问文件，不能安全地从解密管道执行`pg_restore --list`。因此本步骤的归档结构验证不能替代恢复；下一项“独立位置恢复演练”会使用明确选定的 `backup_id` 解密到隔离目标、实际运行`pg_restore`并验证结构，绝不覆盖活动数据库。
