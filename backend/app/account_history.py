"""本人问答工作区的数据库快照；身份只取服务端已认证user_id。"""

import json
import re
from datetime import UTC, datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, Table, Uuid, select, update
from sqlalchemy.exc import IntegrityError

from app.auth_bootstrap import metadata

account_conversation_history = Table(
    "account_conversation_history",
    metadata,
    Column("user_id", Uuid(as_uuid=False), ForeignKey("app_user.user_id"), primary_key=True),
    Column("revision", Integer, nullable=False),
    Column("workspace", JSON, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)


class HistoryConflict(ValueError):
    pass


def validate_workspace(body):
    if not isinstance(body, dict) or set(body) != {"currentSessionId", "sessions"}:
        raise ValueError("历史格式无效。")
    sessions = body.get("sessions")
    if not isinstance(sessions, list) or not 1 <= len(sessions) <= 24:
        raise ValueError("最多保存24个会话。")
    ids = set()
    for session in sessions:
        if not isinstance(session, dict) or not re.fullmatch(
            r"web-[a-zA-Z0-9-]{8,80}", str(session.get("id", ""))
        ):
            raise ValueError("会话编号无效。")
        if session["id"] in ids:
            raise ValueError("会话编号重复。")
        ids.add(session["id"])
        if not isinstance(session.get("turns"), list) or len(session["turns"]) > 20:
            raise ValueError("每个会话最多保存20轮问答。")
        for key, limit in [("title", 80), ("customTitle", 80), ("draft", 1000)]:
            value = session.get(key, "")
            if not isinstance(value, str) or len(value) > limit:
                raise ValueError("会话内容超出长度限制。")
        for turn in session["turns"]:
            if not isinstance(turn, dict):
                raise ValueError("问答记录格式无效。")
            for key, limit in [("question", 1000), ("answer", 100000)]:
                value = turn.get(key, "")
                if not isinstance(value, str) or len(value) > limit:
                    raise ValueError("问答记录超出长度限制。")
    if body["currentSessionId"] not in ids:
        raise ValueError("当前会话不存在。")
    if len(json.dumps(body, ensure_ascii=False, allow_nan=False).encode()) > 2_000_000:
        raise ValueError("历史快照超过2MB。")

    # 不接受身份／认证凭据混入历史字段；用户ID只来自Cookie认证结果。
    def inspect(value):
        if isinstance(value, dict):
            if any(
                str(k).lower()
                in {
                    "password",
                    "password_hash",
                    "token",
                    "cookie",
                    "authorization",
                    "user_id",
                    "owner",
                }
                for k in value
            ):
                raise ValueError("历史不能包含身份或认证凭据字段。")
            for item in value.values():
                inspect(item)
        elif isinstance(value, list):
            for item in value:
                inspect(item)

    inspect(body)
    return body


class AccountHistory:
    def __init__(self, engine):
        self.engine = engine

    def load(self, user_id):
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    select(account_conversation_history).where(
                        account_conversation_history.c.user_id == user_id
                    )
                )
                .mappings()
                .one_or_none()
            )
        return {
            "workspace": row["workspace"] if row else None,
            "revision": row["revision"] if row else 0,
        }

    def save(self, user_id, workspace, revision):
        body = validate_workspace(workspace)
        try:
            with self.engine.begin() as connection:
                row = connection.execute(
                    select(account_conversation_history.c.revision)
                    .where(account_conversation_history.c.user_id == user_id)
                    .with_for_update()
                ).one_or_none()
                current = row.revision if row else 0
                if current != revision:
                    raise HistoryConflict("历史已在其他页面更新，请刷新后继续。")
                values = dict(workspace=body, revision=current + 1, updated_at=datetime.now(UTC))
                if row:
                    changed = connection.execute(
                        update(account_conversation_history)
                        .where(
                            account_conversation_history.c.user_id == user_id,
                            account_conversation_history.c.revision == current,
                        )
                        .values(**values)
                    )
                    if changed.rowcount != 1:
                        raise HistoryConflict("历史已在其他页面更新，请刷新后继续。")
                else:
                    connection.execute(
                        account_conversation_history.insert().values(user_id=user_id, **values)
                    )
        except IntegrityError:
            raise HistoryConflict("历史已在其他页面更新，请刷新后继续。") from None
        return {"revision": revision + 1}
