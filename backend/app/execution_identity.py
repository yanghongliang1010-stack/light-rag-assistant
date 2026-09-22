# =============================================================================
# QA Core 模块说明：backend/app/execution_identity.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""运行幂等身份：只保存不可逆摘要，不保存问题或请求正文。"""

from __future__ import annotations

from hashlib import sha256
from uuid import UUID, uuid4

IDEMPOTENCY_REF_VERSION = "agent-run-idempotency-v1"
_HEX_TO_ALPHA = str.maketrans("0123456789abcdef", "abcdefghijklmnop")


def idempotency_ref(idempotency_key: str | None) -> str:
    """将客户端轮次 UUID 或本机生成 UUID 转为不可逆、可持久化的短引用。

    固定图所有现有 Tool 均是只读，因此引用的当前作用是把一次执行及其重试
    关联起来，不把同一轮次的重试误判成新的写意图。未来引入写 Connector 时，
    只能使用同一引用实施去重，不能接受问题文本或任意调用方字符串作为键。
    """
    if idempotency_key is None:
        token = str(uuid4())
    else:
        try:
            token = str(UUID(idempotency_key))
        except (AttributeError, ValueError) as error:
            raise ValueError("IDEMPOTENCY_KEY_INVALID") from error
    material = f"{IDEMPOTENCY_REF_VERSION}:{token}".encode("utf-8")
    # 只使用字母编码，避免运行轨迹中的不可逆引用偶然出现业务数值样式片段，
    # 也让正文泄漏扫描不把摘要误判为业务事实。
    return sha256(material).hexdigest()[:24].translate(_HEX_TO_ALPHA)
