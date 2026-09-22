# QA Core 运行档案

## 固定访问入口

- 地址：`http://127.0.0.1:8011/`
- 访问范围：当前 Mac 本机回环访问。
- 负责人：项目负责人本人。

## 运行单元

| 单元 | LaunchAgent 标签 | 职责 |
| --- | --- | --- |
| Web | `com.nes-ai.qa-core-pilot-web` | 登录、问答、导入、任务状态、商品目录与系统看板 |
| Redis | `com.nes-ai.qa-core-pilot-redis` | 导入任务 broker |
| Worker | `com.nes-ai.qa-core-pilot-worker` | 导入校验、发布和 Checkpoint 执行 |

## 当前运行基线

- 数据库迁移基线：`0036_user_profile_preferences`。
- 控制面基线：13 个 Agent、9 条工作流、26 项运行时 Skill、11 个只读 Tool。
- 问答缓存：独立、只读且证据完整的回答在当前 Web 进程内短时缓存；默认 TTL 45 秒、容量 512、同键等待 25 秒。Key 以当前进程 HMAC 隔离用户、运行时和数据/知识版本，不记录原问题或回答。上传资料、发布知识库以及激活 Agent/Skill/工作流会清空该进程缓存。
- 本缓存不跨进程、不写 Redis、不作为业务事实来源；连续追问、编号选择、澄清、拒答、错误和降级都会旁路。详细合同见 [缓存合同](CACHE_CONTRACT.md)。

## 日常检查

```bash
curl -fsS http://127.0.0.1:8011/api/v1/health/live
curl -fsS http://127.0.0.1:8011/api/v1/health/ready
curl -fsS http://127.0.0.1:8011/api/v1/system/metrics/imports
curl -fsS http://127.0.0.1:8011/api/v1/system/metrics/ai
```

`live=ok`只表示 Web 进程响应；`ready=ready`还应逐项确认 PostgreSQL、Redis 与
Worker 状态。导入指标的`queue_depth`和`active_task_count`用于重启前确认没有进行中
任务，但不等于 Redis broker 的精确队列长度。

AI 指标中的`query_response`只反映当前 Web 进程的短时缓存聚合；重启后计数与内容均会清空。它不能用于推导 Redis 命中率、跨进程容量或生产 SLA。

导入、问答、任务状态与运行指标均从 Web 入口使用；备份、恢复和告警按对应 Runbook 执行。

## 恢复入口

当 Web 未响应时，先确认没有进行中导入，再依次执行
`zsh scripts/install_pilot_import_runtime.sh`和
`zsh scripts/install_pilot_web_launch_agent.sh`，随后重新检查`live`、`ready`与导入指标。
导入任务保持在数据库状态机中，恢复时按任务状态和 Checkpoint 继续处理，不手工修改
任务或数据版本。

## 访问扩展

当前运行方式不开放局域网或公网访问。未来需要公网访问时，先完成域名、HTTPS、防火墙和最小暴露面配置，再单独进行浏览器验收。
