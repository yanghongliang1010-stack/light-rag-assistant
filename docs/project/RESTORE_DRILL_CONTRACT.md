# 隔离恢复演练合同

```bash
.venv/bin/python scripts/run_isolated_restore_drill.py \
  --environment pilot \
  --backup-id <明确的备份 ID> \
  --confirm-isolated-restore
```

脚本只接受一个已完成、SHA-256 匹配、权限受控的 AES-256-GCM 备份。它从 macOS 登录钥匙串读取既有密钥，将归档解密到私有 `restore-exercises/` 下的权限`0600`临时文件，创建随机命名的隔离 PostgreSQL 数据库，执行`pg_restore`，验证迁移版本与`app_user`表存在。

验证完成后，脚本删除临时明文归档并删除本次创建的隔离数据库；活动 Pilot 数据库、原始文件和备份密文都不会被覆盖或删除。恢复记录只保留恢复 ID、备份 ID、验证状态和清理状态，不含数据库名、绝对路径、密钥或业务内容。

由于本机 FileVault 当前关闭，临时明文仅在隔离恢复期间存在，且受目录`0700`、文件`0600`限制后立即删除。该演练证明“备份可恢复到隔离目标”，不授权切换或覆盖活动 Pilot 数据库；任何真实切换仍需项目负责人单独确认。
