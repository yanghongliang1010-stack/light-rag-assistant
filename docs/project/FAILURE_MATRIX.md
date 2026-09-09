# QA Core 依赖失败矩阵

> 状态：`0.1-confirmed`（设计合同；未启动数据库、Redis、Worker、Embedding、Rerank 或 LLM，未执行故障演练）
>
> 确认日期：2026-08-23
>
> 适用范围：当前 Mac、本机单负责人、`dataco_local_only`模式

## 1. 总原则

1. PostgreSQL 是用户、会话、版本、任务、业务事实和发布状态的唯一事实来源；Redis、Celery、缓存、索引和模型都不能替代它。
2. 任一依赖异常时，候选、失败、隔离版本永远不可查询；已发布版本只能在数据库仍确认其有效时使用。
3. 依赖失败不能促使系统猜测销售、库存、退款、成本、分润、规则或实时事实；应返回受控降级或失败原因。
4. DataCo 本机模式下外部 Embedding、Rerank 与 LLM 是**预期禁用**，不是“服务宕机”。不因它们未配置、无密钥或未连通而产生故障告警。
5. 恢复只能按 [IMPORT_RECOVERY_CONTRACT.md](IMPORT_RECOVERY_CONTRACT.md)、[CACHE_CONTRACT.md](CACHE_CONTRACT.md) 和 [OBSERVABILITY_CONTRACT.md](OBSERVABILITY_CONTRACT.md) 执行；不得手工改任务状态、覆盖已发布事实、删除原始数据或启用外部服务。

## 2. 依赖状态判定

| 状态 | 含义 | 是否触发故障告警 |
| --- | --- | --- |
| `READY` | 已批准、已配置，并通过未来受控健康检查 | 否 |
| `DEGRADED` | 依赖可部分使用或已有安全替代路径 | 依赖影响决定；只在规则规定时 |
| `UNAVAILABLE` | 应该可用但健康检查失败或调用失败 | 按本矩阵与可观察性合同 |
| `DISABLED_BY_POLICY` | 当前范围明确禁止使用，未配置即正确 | 否；记录受控配置状态即可 |
| `NOT_IMPLEMENTED` | 尚未安装或接入，不能假装健康/失败 | 否；不产生运行告警 |

当前所有依赖均属于`NOT_IMPLEMENTED`；其中外部 Embedding、Rerank、LLM 还同时受`DISABLED_BY_POLICY`约束。下列“失败后的行为”是未来实施并达到`READY`时必须遵守的合同，不代表当前已经具备运行能力。

## 3. 依赖失败主矩阵

| 依赖 | 当前策略 | `UNAVAILABLE` 时允许继续的能力 | 必须停止/拒绝的能力 | 用户可见结果与数据状态 | 恢复与告警 |
| --- | --- | --- | --- | --- | --- |
| PostgreSQL | 正式唯一事实库；未安装 | 无需读取数据库的静态故障页 | 登录、会话校验、所有结构化/RAG/混合查询、上传登记、任务状态查询、导入与发布 | 返回`DEPENDENCY_DB_UNAVAILABLE`；不读取缓存作替代，不发布、不写入，无法确认已发布版本 | `DB_UNAVAILABLE` P1；项目负责人停止导入/写入，确认数据库与已发布版本后恢复 |
| Redis broker + cache | broker 仅传`task_id`；缓存只加速已发布只读结果；未安装 | 已在 Worker 内领取的任务可在数据库仍可用时完成；结构化/RAG 查询绕过缓存直读数据库/私有索引 | 新任务投递、依赖 broker 的待领取导入；缓存不作为回退事实 | 新上传已提交时保持`pending`并显示等待投递；现有问答不因缓存失败拒绝；当前版本不变 | 有`pending`任务且 Redis 持续不可用触发`REDIS_DISPATCH_BLOCKED` P2；恢复后重投相同`task_id`，不建重复批次 |
| Celery Worker | 只运行`INGEST_AND_PUBLISH`；未安装 | 登录、普通问答、结构化查询、RAG 查询和已发布版本读取 | 新导入的校验/处理/索引/发布；不要在 API 请求线程内替代执行 | 导入停在`pending`或按未来领取/心跳规则识别为卡住；旧已发布版本继续可查 | 有活跃导入且心跳过期触发`WORKER_STALE`/`IMPORT_STUCK` P2；按 Checkpoint 与恢复合同处理，不直接修改状态 |
| Embedding | DataCo 模式外部服务禁用；正式本地实现未选择 | 结构化查询、已有本地检索索引的读取、无 RAG 需求的问题 | 任何新的依赖 Embedding 的文档向量化/知识库发布；不得改发外部云服务 | 当前无授权文档时继续`MISSING_AUTHORIZED_AFTERSALES_RULES`；未来新文档不能发布为新知识库版本，旧已发布知识库保留 | 当前`DISABLED_BY_POLICY`不告警；若未来经批准启用后异常，记录`dependency.checked`，新知识库发布失败且由后续范围/告警规则决定处理 |
| Rerank | DataCo 模式外部服务禁用；正式本地实现未选择 | 结构化查询；RAG 在检索合同明确允许时可用基础本地排序返回受控引用 | 不能把 Rerank 失败伪装为已重排；若当前检索合同要求重排，则不发布/不使用该新知识库版本 | 返回基础检索结果并标`degraded`，或返回`DEPENDENCY_RERANK_UNAVAILABLE`；不得生成无来源结论 | 当前`DISABLED_BY_POLICY`不告警；未来经批准启用后，记录降级与质量指标，按检索合同决定是否告警 |
| LLM | 默认禁用；唯一例外为负责人批准的 DeepSeek `deepseek-v4-flash`双证据组织器，模型适配器不承担事实计算 | 结构化数字、受控模板、追问、拒答、人工确认和带本地引用的检索式回答 | 任何把模型当数据库、生成无证据经营结论、向 DeepSeek 发送原始订单/个人信息/完整私有文件，或改发未批准提供商的路径 | 混合链路在双证据已取得时，外部模型失败返回`answer_mode=mixed_local_evidence_fallback`及本地结构化/授权检索证据；不夸大为“AI 已分析”，不改变数据/知识版本 | 默认`DISABLED_BY_POLICY`不告警；获批配置异常时记录受控失败码，不能跨提供商重试，详见`CLOUD_MODEL_FALLBACK_CONTRACT.md` |

## 4. 面向路由的降级规则

| 路由/操作 | DB 不可用 | Redis 不可用 | Worker 不可用 | Embedding/Rerank/LLM 禁用或不可用 |
| --- | --- | --- | --- | --- |
| `STRUCTURED_METRIC` | 拒绝：`DEPENDENCY_DB_UNAVAILABLE` | 缓存旁路，数据库计算继续 | 不受影响 | 不受影响；模型不得替代计算 |
| `RAG_DOCUMENT` | 拒绝：`DEPENDENCY_DB_UNAVAILABLE` | 缓存旁路；私有索引读取继续 | 已发布知识库读取不受影响 | 无授权文档仍为`MISSING_AUTHORIZED_AFTERSALES_RULES`；LLM 不可用时返回本地引用/模板；Embedding/Rerank按第 3 节降级 |
| `MIXED_ANALYSIS` | 拒绝：`DEPENDENCY_DB_UNAVAILABLE` | 缓存旁路；可计算部分继续 | 不受影响 | 先返回已验证结构化部分；缺模型时不生成额外解释，文档侧按 RAG 规则 |
| `CLARIFY` / `UNAVAILABLE` / `HUMAN_CONFIRMATION` | 可返回最小静态“系统暂不可确认”提示，不读取旧缓存 | 不受影响 | 不受影响 | 不受影响 |
| 上传与导入 | 拒绝：不接收/不登记 | 可登记后保持`pending`，不承诺已投递 | 可登记后等待 Worker；不在 Web 线程处理 | 当前不处理云模型；未来索引依赖失败时不发布新知识库版本 |
| 已发布版本查询 | 不可确认当前版本，拒绝 | 缓存旁路后数据库读取 | 不受影响 | 模型禁用不影响结构化事实；RAG 只返回可验证引用 |

任何数据库不可用场景下，即使 Redis 有命中缓存，也不能返回其中的业务结果，因为系统无法重新确认该结果对应的版本是否仍有效、是否已经退役或是否符合当前权限。

## 5. 导入与发布中的故障不变量

1. Redis 不可用时，已提交但未投递的任务保持`pending`；恢复后只投递原`task_id`。
2. Worker 中断、重投递或重启时，数据库 Checkpoint、幂等键和活跃尝试约束决定是否继续；不能依据 Celery 结果或内存猜测。
3. 数据库在处理/发布期间不可用时，任何未完成事务不得使候选版本成为可查询版本；数据库恢复后由受控状态和 Checkpoint 决定下一步。
4. Embedding/Rerank/LLM 不可用绝不影响已发布的结构化事实版本；它们也不能让缺失库存、退款或售后文档变成可回答。
5. 缓存清理失败不能回滚已发布版本；版本化 Key 使新请求只指向数据库确认的新版本。

## 6. 健康检查、事件与验证要求

未来健康检查只报告“当前策略下应当存在的依赖”：数据库、Redis（仅当 broker/cache 已启用）、Worker（仅当有活跃导入）和本地索引（仅当有已发布知识库）。外部 Embedding、Rerank 与 LLM 在`dataco_local_only`模式必须报告`DISABLED_BY_POLICY`，不能被健康检查判为失败。

实现时应按 [OBSERVABILITY_CONTRACT.md](OBSERVABILITY_CONTRACT.md) 记录`dependency.checked`、`import.state_changed`、`query.completed`和`security.boundary_blocked`等受控事件，并使用其中的告警规则；不记录原始请求、业务明细、文档片段、密钥或外部地址。

在阶段 6/9 的受控验证中至少演练：数据库拒绝查询、Redis 下缓存旁路与`pending`投递、Worker 中断后的安全恢复、模型禁用时的模板/引用回答，以及候选版本不因任一故障暴露。所有演练先使用公开合成夹具；真实数据和任何外部服务需要单独批准。

## 7. 下一项

Prompt、模型、知识库、指标口径和数据批次版本规则已固定在 [VERSION_CONTRACT.md](VERSION_CONTRACT.md)，保持本矩阵的`DISABLED_BY_POLICY`边界并区分“计划模型”与“实际运行模型”。最小安全边界已固定在 [SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md)，部署/备份/恢复/回滚合同已固定在 [DEPLOYMENT_PLAN.md](DEPLOYMENT_PLAN.md)，环境隔离与安全模板已固定在 [ENVIRONMENT_CONTRACT.md](ENVIRONMENT_CONTRACT.md)。下一项建立数据库迁移和初始化管理员方式。
