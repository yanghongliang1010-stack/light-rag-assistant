# QA Core 阶段 9 单元测试覆盖清单

> 状态：`implemented-synthetic-verified`
>
> 确认日期：2026-08-24

本清单只覆盖阶段 9 的第一项：指标公式、路由、导入校验和权限。所有用例使用公开合成 SQLite、内存对象或受控替身；不读取真实数据、不连接 Redis/PostgreSQL、不启动 Worker 或浏览器。

| 覆盖领域 | 正常路径 | 拒绝/边界路径 | 主要测试文件 |
| --- | --- | --- | --- |
| 指标公式 | 销售额、销量、记录利润、记录利润率按正式销售状态聚合；双日期差值与展示口径固定 | 利润率分母为 0、比较基准为 0、候选版本、无已发布版本、越出日期覆盖、未白名单指标与 SQL 标记 | `tests/test_structured_metrics.py` |
| 路由 | 结构化、授权文档、混合、商品/订单/文档管理与知识问答分支均有稳定原因码 | 高风险动作优先、库存/退款/实时/售后缺失拒答、时间或排序条件不足追问 | `tests/test_routing.py`、`tests/test_golden_question_regression.py` |
| 导入校验 | 先登记后投递、幂等复用、合成 Worker 校验/发布、Checkpoint 与隔离报告 | 文件数量、批次类型、会话模式、必填元数据、日期范围、敏感字段、重复明细、错误金额与临时依赖失败 | `tests/test_import_admission.py`、`tests/test_ingestion_worker.py` |
| 权限 | Argon2id 密码校验、会话摘要、退出/过期、CSRF、管理员任务状态查询 | 无登录拒绝、注册入口不存在、非法登录名、登录锁定、任务仅返回当前用户自己的记录 | `tests/test_auth_bootstrap.py`、`tests/test_import_status.py`、`tests/test_web_security.py` |

## 已知测试边界

- SQLite 证明查询/事务合同，不证明 PostgreSQL 驱动、连接超时或真实迁移运行。
- Celery、Redis、模型和浏览器测试属于后续阶段 9 独立任务；本清单不把替身测试表述为集成或端到端验证。
- “权限”在第一版仅指预置单负责人账号、有效会话、CSRF 与按提交人隔离任务；不代表多租户或角色权限系统。

## 复跑命令

```bash
QA_CORE_ENV=test QA_CORE_TESTING=true QA_CORE_EXTERNAL_AI_ENABLED=false \
RAG_PROVIDER=local MODEL_PROVIDER=disabled .venv/bin/python -m unittest \
tests.test_structured_metrics tests.test_routing tests.test_golden_question_regression \
tests.test_import_admission tests.test_ingestion_worker tests.test_auth_bootstrap \
tests.test_import_status tests.test_web_security -q
```
