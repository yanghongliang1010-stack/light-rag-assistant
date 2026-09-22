# =============================================================================
# QA Core 模块说明：backend/app/persistent_memory.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""PostgreSQL 持久化的会话承接状态。

仅保存实体编号、意图、工具名和展示偏好；问题、回答、工具参数和业务数值都不
进入此表。它的用途是服务重启后仍能理解“这个商品”“继续分析”等安全指代。
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import make_url

from app import import_models  # noqa: F401
from app.import_models import chat_session_context
from app.runtime_reliability import create_runtime_engine
from app.settings import _bounded_int, load_dotenv

CONVERSATION_CONTEXT_CONTRACT = "conversation-context-postgresql-v1"


class SqlConversationContextRepository:
    """受限的会话状态持久层，按 TTL 自动失效。"""

    def __init__(self, engine: Engine, *, ttl_seconds: int) -> None:
        self.engine = engine
        self._ttl = timedelta(seconds=ttl_seconds)

    def load(self, session_id: str) -> tuple[dict[str, str], int] | None:
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            row = (
                connection.execute(
                    select(chat_session_context).where(
                        chat_session_context.c.session_id == session_id
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                return None
            expires_at = row["expires_at"]
            if expires_at <= now:
                connection.execute(
                    delete(chat_session_context).where(
                        chat_session_context.c.session_id == session_id
                    )
                )
                return None
            raw_facts = row["facts"]
            facts = (
                {
                    str(key): str(value)
                    for key, value in raw_facts.items()
                    if isinstance(key, str) and isinstance(value, str)
                }
                if isinstance(raw_facts, dict)
                else {}
            )
            return facts, int(row["recent_turn_count"])

    def save(self, session_id: str, facts: dict[str, str], recent_turn_count: int) -> None:
        now = datetime.now(UTC)
        values = {
            "session_id": session_id,
            "facts": dict(facts),
            "recent_turn_count": int(recent_turn_count),
            "updated_at": now,
            "expires_at": now + self._ttl,
        }
        with self.engine.begin() as connection:
            existing = connection.execute(
                select(chat_session_context.c.session_id).where(
                    chat_session_context.c.session_id == session_id
                )
            ).first()
            if existing is None:
                connection.execute(chat_session_context.insert().values(**values))
            else:
                connection.execute(
                    chat_session_context.update()
                    .where(chat_session_context.c.session_id == session_id)
                    .values(**values)
                )

    def clear(self, session_id: str) -> bool:
        with self.engine.begin() as connection:
            result = connection.execute(
                delete(chat_session_context).where(chat_session_context.c.session_id == session_id)
            )
        return bool(result.rowcount)


def repository_from_environment() -> SqlConversationContextRepository | None:
    """只在 Pilot 显式开启且连接为 PostgreSQL 时构建；测试不继承本机配置。"""
    load_dotenv()
    if os.getenv("QA_CORE_CONVERSATION_CONTEXT_PERSISTENCE_ENABLED", "false").lower() != "true":
        return None
    if os.getenv("QA_CORE_ENV", "").strip().lower() != "pilot":
        raise RuntimeError("CONVERSATION_CONTEXT_PERSISTENCE_PILOT_REQUIRED")
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    if not database_url or not make_url(database_url).drivername.startswith("postgresql"):
        raise RuntimeError("CONVERSATION_CONTEXT_PERSISTENCE_REQUIRES_POSTGRESQL")
    return SqlConversationContextRepository(
        create_runtime_engine(database_url),
        ttl_seconds=_bounded_int(
            "QA_CORE_CONVERSATION_CONTEXT_TTL_SECONDS", default=1_800, minimum=60, maximum=86_400
        ),
    )
