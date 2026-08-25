# QA Core 月度维护计划

负责人每月选择一个固定工作日执行本计划。目标是让依赖、运行数据、备份与告警保持可追踪、可恢复的状态；维护结果记录到私有 `exports/`，不写入业务明细、原始文件、凭据或密钥。

## 1. 月度检查顺序

| 顺序 | 工作项 | 完成标准 |
| --- | --- | --- |
| 1 | 服务检查 | Web 可登录，存活端点正常，任务状态与系统看板可访问。 |
| 2 | 依赖复查 | 记录 Python 与锁定依赖当前版本；确认是否存在有明确修复目标的升级。 |
| 3 | 回归验证 | 在隔离环境执行格式检查与核心自动回归。 |
| 4 | 数据与运行区复查 | 核对私有运行区容量、导入状态、日志轮转和备份清单。 |
| 5 | 告警复查 | 运行受控告警检查，核对命中规则、Runbook 和后续处理记录。 |
| 6 | 恢复准备 | 抽查备份清单的校验结果；按季度或重大变更后完成一次隔离恢复演练。 |
| 7 | 维护记录 | 在私有记录中写入日期、版本、结果、问题和下月动作。 |

## 2. 依赖升级规则

1. 只有安全修复、明确缺陷修复或已确认功能需求才进入升级候选；不为追新而批量升级。
2. 每次候选升级先记录影响包、原因、目标版本、兼容风险和回退方式，再修改 `requirements.lock`。
3. 在新的隔离虚拟环境完成安装、`pip check`、Ruff 与核心回归；通过后才允许合入发布范围。
4. 涉及数据库、认证、队列或 Web 框架的升级，先创建加密备份并按 [版本兼容规则](COMPATIBILITY_RULES.md) 走迁移与发布清单。
5. 未通过验证的升级不进入 Pilot；保留已验证锁定版本并记录失败原因。

## 3. 数据、日志与备份复查

- 检查私有运行区的可用容量；出现低容量告警时，按 `RB-PRIVATE-DISK-LOW-V1` 处理并暂停新的导入。
- 确认原始导入文件、隔离文件、当前发布版本、任务记录与备份仍在受控私有目录中。
- 核对日志轮转是否遵守当前大小与数量上限；日志不复制到 Git、截图或公开材料。
- 核对最近备份清单的校验状态；在数据库迁移、数据发布、恢复或回滚前额外创建备份。
- 数据保留每 90 天复查一次。任何实际删除、覆盖、移动或压缩私有文件均需项目负责人单独确认，且不得影响唯一原始副本、当前发布版本、隔离记录或可验证备份。

## 4. 告警复查

执行：

```bash
env QA_CORE_ALERTING_ENABLED=true QA_CORE_ALERT_CHANNEL=macos_notification \
  .venv/bin/python -m scripts.check_alerts
```

对每条命中规则，在私有维护记录中填写：规则 ID、检查时间、安全聚合、采取动作和复核时间。导入失败、等待超时和容量不足分别遵循 [导入告警 Runbook](ALERT_RUNBOOKS.md)。

## 5. 季度与重大变更附加项

- 每季度至少执行一次隔离恢复演练，并核对迁移与认证表验证记录。
- 应用发布、依赖升级、数据库迁移或大批次数据发布后，重新核对发布标签、应用版本、迁移 head 和核心流程。
- 每个主要阶段结束时复查数据保留、备份与告警规则是否仍适合当前容量和使用频率。

## 6. 私有维护记录模板

```text
month: YYYY-MM
checked_at: <本机时间>
application_version: <版本>
git_commit: <提交>
migration_head: <迁移版本>
dependency_review: normal | upgrade_planned | upgrade_completed
core_regression: passed | failed
storage_review: normal | action_required
backup_review: verified | action_required
alert_review: no_action | handled
restore_drill: not_due | completed | action_required
issues_and_next_actions: <仅受控摘要>
owner_reviewed: true
```

本计划与 [日常运行 SOP](DAILY_OPERATIONS_SOP.md) 配合使用：日常记录保障连续使用，月度计划负责版本、容量、备份、告警与恢复能力的周期性复查。
