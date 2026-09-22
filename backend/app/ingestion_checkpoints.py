# =============================================================================
# QA Core 模块说明：backend/app/ingestion_checkpoints.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""导入 Checkpoint 的固定名称、顺序与受控摘要边界。"""

from __future__ import annotations

CHECKPOINT_HANDLER_VERSION = "ingestion-worker-v1"

MANIFEST_LOCKED = (10, "MANIFEST_LOCKED")
INPUTS_VERIFIED = (20, "INPUTS_VERIFIED")
SCHEMA_AND_KEYS_VALIDATED = (30, "SCHEMA_AND_KEYS_VALIDATED")
CANDIDATE_VERSION_ALLOCATED = (40, "CANDIDATE_VERSION_ALLOCATED")
PRODUCT_SNAPSHOT_STAGED = (50, "PRODUCT_SNAPSHOT_STAGED")
ORDER_FACTS_STAGED = (60, "ORDER_FACTS_STAGED")
# 阶段 14：单实体域批次在同一序号写入各自的事实落地检查点
# （每任务只含一种域实体，(task_id, sequence_no) 唯一约束不受影响）。
EXPENSE_FACTS_STAGED = (60, "EXPENSE_FACTS_STAGED")
LEAD_FACTS_STAGED = (60, "LEAD_FACTS_STAGED")
REFUND_FACTS_STAGED = (60, "REFUND_FACTS_STAGED")
INVENTORY_FACTS_STAGED = (60, "INVENTORY_FACTS_STAGED")
RECONCILIATION_PASSED = (70, "RECONCILIATION_PASSED")
INDEX_REQUIREMENT_DECIDED = (80, "INDEX_REQUIREMENT_DECIDED")
INDEX_VERIFIED_OR_NA = (90, "INDEX_VERIFIED_OR_NA")

ALLOWED_CHECKPOINT_SUMMARY_KEYS = {
    "candidate_data_version_id",
    "domain_record_count",
    "file_count",
    "index_required",
    "index_result",
    "inventory_snapshot_count",
    "order_detail_count",
    "product_count",
    "total_byte_count",
}


def checkpoint_summary(**values: int | bool | str) -> dict[str, int | bool | str]:
    """拒绝原始行、私有路径和任意自由文本进入 Checkpoint 摘要。"""
    if set(values) - ALLOWED_CHECKPOINT_SUMMARY_KEYS:
        raise ValueError("CHECKPOINT_SUMMARY_KEY_REJECTED")
    if any(not isinstance(value, (bool, int, str)) for value in values.values()):
        raise ValueError("CHECKPOINT_SUMMARY_VALUE_REJECTED")
    return dict(values)
