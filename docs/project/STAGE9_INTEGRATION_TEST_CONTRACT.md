# 阶段 9 集成测试合同

## 目的

本合同只覆盖 TASKS 阶段 9 的“数据库、Redis、Worker、RAG 和模型适配器”集成测试。所有默认用例只使用公开合成输入、临时目录和回环地址；不读取私有数据、不加载 `.env`，也不连接第三方模型或云端 RAG。

## 默认可执行的本机协议集成

`tests/test_local_protocol_integration.py` 包含两条默认执行的用例：

| 覆盖面 | 实际依赖 | 验收点 | 不代表 |
| --- | --- | --- | --- |
| 数据库与 Worker | 临时文件 SQLite、Celery `memory://`、真实 Celery `solo` 消费线程、公开合成 CSV | 入队的 `task_id` 被 Worker 消费，导入任务完成，版本发布 | PostgreSQL Pilot、Redis broker、真实业务导入 |
| RAG 与模型适配器 | 本机 `127.0.0.1` 临时 HTTP 服务器 | Embedding、Rerank、兼容模型适配器实际 POST JSON，认证头和响应协议正确 | 百炼、任意外部模型或真实本地模型已运行 |

内存 broker 是测试替身，不能称为 Redis 验证；回环 HTTP 服务也是协议替身，不能称为真实提供商或模型调用成功。

## 真实 Redis 的显式门禁

仓库没有自动安装、启动或连接 Redis。只有负责人已经准备好独立的**本机回环** Redis 后，才可运行：

```zsh
QA_CORE_INTEGRATION_REDIS_URL='redis://127.0.0.1:6379/15' \
QA_CORE_ENV=test QA_CORE_TESTING=true QA_CORE_EXTERNAL_AI_ENABLED=false RAG_PROVIDER=local \
.venv/bin/python -m unittest tests/test_local_protocol_integration.py -v
```

该用例只执行 Redis `PING` 和 Celery Redis transport 建连，不投递消息、不创建业务任务、不删除键。地址必须是 `127.0.0.1`、`localhost` 或 `::1`；未设置变量时会明确跳过。`/15` 只是建议的专用测试库，使用前必须确认它不会影响任何已有服务。

## 证据等级与下一步

默认套件通过时，数据库/Worker/协议适配器属于 Gate 2 自动化验证。真实 Redis URL 门禁通过后，才能把 Redis 适配器补充为真实本机依赖验证；它仍不等于 Pilot、浏览器流程、真实数据或第三方模型验证。

2026-08-24 已用官方 Redis 7.4.2 的临时源码构建，在无持久化的`127.0.0.1:16379/15`执行该门禁并通过；实例随后执行`shutdown nosave`。该临时二进制不属于项目运行依赖，也不应作为正式部署安装方式。
