# QA Core 最终操作手册与范围说明

## 快速使用

1. 打开 `http://127.0.0.1:8011/` 并登录。
2. 在“导入数据”提交当天文件，在“任务状态”等待任务完成。
3. 在问答区查询商品、经营指标或复盘问题；查看来源、日期和版本。
4. 在“系统看板”查看服务、导入与运行指标。
5. 对独立只读问题可连续提问验证短时缓存；回答来源区会显示`miss`、`hit`、`coalesced`或`bypassed`。
6. 日常按 [日常运行 SOP](DAILY_OPERATIONS_SOP.md) 记录，月度按 [月度维护计划](MONTHLY_MAINTENANCE_PLAN.md) 复查。

## 常用文档

- 架构： [最终架构总览](FINAL_ARCHITECTURE.md)
- 导入、异常、备份与恢复： [日常运行 SOP](DAILY_OPERATIONS_SOP.md)
- 管理员登录恢复： [管理员恢复 SOP](ADMIN_RECOVERY_SOP.md)
- 版本、迁移与发布： [版本兼容规则](COMPATIBILITY_RULES.md)
- 演示： [演示脚本](DEMO_SCRIPT.md)
- 验证： [证据矩阵](EVIDENCE_MATRIX.md)
- 最终文档与公开数据验收： [验收清单](FINAL_DOCUMENTATION_AND_DATA_ACCEPTANCE.md)

## 当前运行范围

- 单负责人、本机访问、登录保护的 Web 系统；
- 支持导入任务、商品目录、结构化指标问答、版本追溯、运行看板、备份与隔离恢复，以及 13 Agent / 9 工作流 / 26 Skill / 11 个只读 Tool 的本地控制面；
- 当前 Tool 事实层是公开合成 Mock。DeepSeek 只完成过一次经批准的公开合成混合调用；真实业务数据、真实 Connector 和真实问题仍不得自动外发；
- 独立只读成功问答使用短时进程内缓存；跨进程、Redis 或多机共享缓存尚未实现。
- 未来需要局域网或公网访问时，先完成域名、HTTPS、防火墙和最小暴露面配置。

## 维护原则

- 不手工修改任务状态、已发布数据版本或迁移记录。
- 数据、备份、恢复记录和运行日志保持在私有数据区，不进入 Git。
- 每次数据格式、Prompt、指标或数据库变更均先按兼容规则验证，再发布。
