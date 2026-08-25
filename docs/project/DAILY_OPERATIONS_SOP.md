# QA Core 日常运行 SOP

适用于项目负责人日常使用 QA Core 的导入、查询、异常处理、备份和恢复工作。所有操作从固定 Web 入口开始；原始文件、备份与运行记录均保存在私有数据区，不进入代码仓库。

## 1. 每日开始前检查

1. 打开 `http://127.0.0.1:8011/`，登录后确认首页可访问。
2. 如需命令行检查，执行：

   ```bash
   curl -fsS http://127.0.0.1:8011/api/v1/health/live
   ```

3. 查看“任务状态”和“系统看板”，确认没有等待中的导入任务，再开始新批次。

Web 未响应时，按照 [运行档案](FINAL_OPERATION_PROFILE.md) 的顺序恢复 Redis、Worker 和 Web，然后再次检查存活端点。

## 2. 每日数据导入

1. 从已登记的数据来源导出当天文件，保留原始导出文件，不在仓库 `data/`、截图或普通日志中保存业务明细。
2. 在私有数据区完成字段、日期范围、时区、金额单位和敏感字段检查；需要的字段与批次登记要求见 [每日数据接入准备单](DAILY_IMPORT_SOURCE_ONBOARDING.md)。
3. 填写本次批次登记：来源、导出时间、业务日期范围、模式、字段版本和文件清单摘要。
4. 在 Web 导入页上传同一批次所需文件，等待任务状态显示全部 Checkpoint 完成（`9/9`）。
5. 导入完成后，核对页面的业务日期、数据版本、行数和关键汇总，再开始问答与复盘。
6. 用 [每日使用记录模板](PILOT_DAILY_LOG_TEMPLATE.md) 在私有 `exports/` 中登记：是否准时、导入结果、抽查结果、查询是否有用和待改进项。

## 3. 查询与复盘

1. 使用明确的商品、日期或对比范围提问；库存、商品目录和经营指标均从已发布数据版本读取。
2. 查看回答中的数据来源、日期范围、版本与计算口径；需要进一步分析时补充时间范围或对象范围。
3. 每日选择关键问题做人工抽查，将“正常 / 待确认 / 需改进”写入私有每日记录。

## 4. 导入异常处理

| 现象 | 处理方式 | 完成确认 |
| --- | --- | --- |
| 导入显示失败 | 按 `RB-IMPORT-FAILED-V1` 查看受控失败环节和处理建议，保留失败记录后创建新的受控尝试。 | 后续任务完成，当前发布版本保持正确。 |
| 导入长时间等待 | 按 `RB-IMPORT-PENDING-STUCK-V1` 依次检查 Web、Worker、Redis 与数据库状态，再按原任务和 Checkpoint 恢复。 | 两次状态检查均不再满足等待超时条件。 |
| 私有运行区容量告警 | 按 `RB-PRIVATE-DISK-LOW-V1` 暂停新导入，先保护原始文件、隔离文件、运行记录和备份。 | 两次容量检查均恢复至阈值以上。 |

异常处理的完整步骤见 [导入告警 Runbook](ALERT_RUNBOOKS.md)。不手工改任务状态、不删除失败历史、不手工发布候选版本。

## 5. 备份与恢复

### 创建备份

在停止新的写入和 Worker 处理后执行：

```bash
.venv/bin/python scripts/create_pilot_backup.py --environment pilot --confirm-create-backup
```

确认生成的私有备份清单包含成功校验结果。备份格式、权限和校验要求见 [备份合同](BACKUP_CONTRACT.md)。

### 恢复核对

恢复只在隔离目标完成。先明确要验证的备份 ID，再执行：

```bash
.venv/bin/python scripts/run_isolated_restore_drill.py \
  --environment pilot \
  --backup-id <备份ID> \
  --confirm-isolated-restore
```

确认恢复记录中的迁移与认证表验证完成、临时明文已清理。完整流程见 [隔离恢复演练合同](RESTORE_DRILL_CONTRACT.md)。

## 6. 告警与日终记录

需要手动复查告警时，执行：

```bash
env QA_CORE_ALERTING_ENABLED=true QA_CORE_ALERT_CHANNEL=macos_notification \
  .venv/bin/python -m scripts.check_alerts
```

在私有运行记录中登记规则 ID、发现时间、安全聚合、处理动作和确认时间；不记录原始文件、订单明细、问题全文、凭据或密钥。

## 7. 每日完成标准

- Web 可登录，存活检查正常；
- 当日批次已完成或异常已按对应 Runbook 记录；
- 查询结果已抽查并登记；
- 备份与告警按计划完成；
- 私有每日记录已补齐。
