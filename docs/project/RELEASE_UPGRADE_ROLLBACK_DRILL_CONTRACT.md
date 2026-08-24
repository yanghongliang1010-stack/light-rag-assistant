# 隔离发布、升级与回滚演练合同

演练前必须存在一个干净、已提交的本地 Git 快照和一个已验证的加密数据库备份。

```bash
.venv/bin/python scripts/run_release_upgrade_rollback_drill.py \
  --environment pilot \
  --backup-id <明确的备份 ID> \
  --confirm-isolated-release-drill
```

脚本拒绝有未提交改动的工作区。它将明确备份恢复到随机命名的隔离 PostgreSQL 数据库，确认备份基线迁移版本后，按当前提交的 Alembic 迁移升级到 head，确认新增`question_execution`表与目标迁移版本；随后回滚到备份基线，确认认证表仍在且升级专属表已移除。

全过程不启动或切换 Web/API、Redis 或 Worker，不覆盖活动 Pilot 数据库，也不推送 Git。完成后会删除临时明文、隔离数据库，并在私有目录留下权限`0600`的受控演练记录。该演练证明当前本地 Git 快照的数据库升级/回滚路径可在隔离环境执行；不代表正式 Pilot 已发布、浏览器已重新验收或活动库可以自动切换。
