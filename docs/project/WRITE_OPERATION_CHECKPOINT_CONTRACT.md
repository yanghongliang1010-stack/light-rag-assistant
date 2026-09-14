# 未来写操作检查点合同（P2.4）

## 当前状态

QA Core 当前没有业务写操作。已登记的 11 个 Tool、Connector Adapter 和 13 个
Agent 均保持只读；`ToolRegistry` 会拒绝 `read_only=false` 的 Tool 注册。本文和
`POST /api/v1/write-operations/preview` 只提供未来启用前的不可执行准入预览，不能
创建任务、调用 Connector、修改库存/订单/退款，或写入业务数据。

预览请求只接收动作标识和客户端 UUID 幂等键，不接收目标系统、业务对象或自由参数。
返回的是不可逆幂等引用和固定检查点；始终为：

- `execution_allowed: false`
- `reason_code: WRITE_OPERATION_DISABLED`

这不是“已支持写操作”，也不是可绕过批准的执行接口。

## 将来的必经检查点

未来每一种写操作均须按以下顺序实现并留下受控元数据证据：

1. `connector_contract`：先登记固定输入/输出 Schema、允许系统、最小权限和证据字段。
2. `dry_run_preview`：在 Adapter 内返回确定的影响范围、前置条件和风险；不得执行。
3. `human_approval`：指定有权限的管理员批准预览结果和变更范围。
4. `second_confirmation`：在短时确认窗口内由同一受控会话再次确认；高风险操作还需双人审批。
5. `idempotency_lock`：用请求 UUID 的不可逆摘要获取唯一锁；重放只能返回既有安全结果。
6. `execution_checkpoint`：执行前后写入状态机检查点，支持暂停、失败恢复和确定的终态。
7. `compensation_contract`：Connector 必须声明幂等补偿/撤销能力、限制和不可补偿情形。
8. `post_execution_audit`：仅保存动作引用、版本、批准/确认引用、状态、时间和错误码，不保存正文或业务明细。

## 启用前提与边界

真实写 Connector 只能在负责人单独确认以下内容后另行开发：业务系统与数据授权、动作
Schema、角色与审批人、影响范围、审计/保留期限、幂等与并发语义、失败补偿、演练和
浏览器/受控试运行验收。写入实现还必须经过静态校验、权限与安全测试、回归比较、人工
批准、灰度和自动回滚门禁。

在这些前提未确认前，Agent、工作流、Mock、Pi Sidecar 和 HTTP API 都不得生成任何执行
能力。Mock 只能用于只读公开合成数据验证，不能把“预览”解释为对未来业务系统的模拟
写入成功。
