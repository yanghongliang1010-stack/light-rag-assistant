# =============================================================================
# QA Core 模块说明：backend/app/write_operation_contract.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""未来业务写操作的不可执行准入合同。

当前项目没有任何写 Tool、Connector 或 Agent。此模块的唯一职责是让未来接入者
先得到统一的预览/审批/幂等/检查点/补偿要求，而不是在聊天或 Studio 中悄然
获得执行能力。它不写数据库、不调用 Connector，也不接受业务目标或自由参数。
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

WRITE_OPERATION_CONTRACT = "future-write-operation-v1"
WRITE_OPERATION_DISABLED = "WRITE_OPERATION_DISABLED"
_OPERATION_KEY_MAX_LENGTH = 64


class WriteOperationContractError(ValueError):
    """写操作预览输入不满足最小安全合同。"""


@dataclass(frozen=True)
class WriteOperationPreview:
    """只包含固定流程元数据，不含业务对象、参数或补偿正文。"""

    operation_key: str
    idempotency_ref: str
    execution_allowed: bool
    reason_code: str
    required_checkpoints: tuple[str, ...]
    compensation_contract_required: bool
    contract_version: str = WRITE_OPERATION_CONTRACT


def preview_future_write_operation(
    *, operation_key: str, idempotency_key: str
) -> WriteOperationPreview:
    """返回未来启用前必须满足的检查点，永远不产生可执行写操作。"""
    normalized_key = operation_key.strip()
    if not normalized_key or len(normalized_key) > _OPERATION_KEY_MAX_LENGTH:
        raise WriteOperationContractError("WRITE_OPERATION_KEY_INVALID")
    try:
        UUID(idempotency_key)
    except (TypeError, ValueError) as error:
        raise WriteOperationContractError("WRITE_OPERATION_IDEMPOTENCY_INVALID") from error
    return WriteOperationPreview(
        operation_key=normalized_key,
        idempotency_ref=sha256(idempotency_key.encode("utf-8")).hexdigest()[:24],
        execution_allowed=False,
        reason_code=WRITE_OPERATION_DISABLED,
        required_checkpoints=(
            "connector_contract",
            "dry_run_preview",
            "human_approval",
            "second_confirmation",
            "idempotency_lock",
            "execution_checkpoint",
            "compensation_contract",
            "post_execution_audit",
        ),
        compensation_contract_required=True,
    )
