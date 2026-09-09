# 公开 API 并发回归检查

## 目的

用短时、可复现的并发请求补足串行容量脚本的覆盖面。该检查用于发现本地 HTTP 路由、认证会话和轻量会话记忆在小并发下的明显回归；它不是生产容量承诺。

## 运行方式

```bash
PATH=/usr/local/bin:$PATH \
QA_CORE_ENV=test \
QA_CORE_TESTING=true \
QA_CORE_EXTERNAL_AI_ENABLED=false \
RAG_PROVIDER=local \
MODEL_PROVIDER=disabled \
.venv/bin/python benchmarks/run_public_api_concurrency_load.py
```

脚本会拒绝未显式设置 `QA_CORE_TESTING=true` 和
`QA_CORE_EXTERNAL_AI_ENABLED=false` 的环境。它启动一次性 SQLite 应用，使用
公开合成管理员和合成数据，并在结束时清理临时目录。

## 覆盖范围

- 8 个并发工作者，每个 15 次请求（合计 120 次）。
- `GET /api/v1/health/live`、`GET /api/v1/system/status` 与已登录的
  `POST /api/v1/chat`（仅系统信息意图）。
- 不上传文件、不发布业务数据、不检索知识库，且不会请求外部模型 API。

结果写入 `benchmarks/results/public_api_concurrency_latest.json`，仅包含请求数、
延迟和吞吐，不记录会话 Cookie、回答文本或业务数据。

## 边界

该检查不覆盖 Redis、Celery、PostgreSQL、导入/检索链路、浏览器渲染、真实多进程
部署或外部模型服务。它只能作为本地合成并发回归证据；上线前仍应在隔离环境完成
受控的全栈压测与观测验证。
