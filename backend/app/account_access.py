"""数据库账号角色及集中权限；客户端不能指定自己的身份或提升权限。"""

from datetime import UTC, datetime

from sqlalchemy import select, update

from app.auth_bootstrap import app_user, auth_session

ADMIN_PREFIXES = (
    "/api/v1/admin",
    "/api/v1/agents",
    "/api/v1/workflows",
    "/api/v1/releases",
    "/api/v1/agent-runs",
    "/api/v1/agent-plans",
    "/api/v1/write-operations",
    # 原普通业务入口被误归为管理："/api/v1/imports/connector-drafts",
    # "/api/v1/external",
    # "/api/v1/knowledge-bases",
    "/api/v1/system/metrics",
)
ADMIN_EXACT = {
    "/api/v1/creative/settings",
    "/api/v1/creative/ads/reports",
    "/api/v1/creative/ads/sync",
}


def requires_admin(path: str, method: str) -> bool:
    path = path.rstrip("/")
    if path in {"/documents", "/api/v1/documents"} and method not in {"GET", "HEAD", "OPTIONS"}:
        return True
    if any(path == prefix or path.startswith(prefix + "/") for prefix in ADMIN_PREFIXES):
        return True
    if path in ADMIN_EXACT and method not in {"GET", "HEAD", "OPTIONS"}:
        return True
    return False


def list_accounts(engine):
    with engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                select(
                    app_user.c.user_id,
                    app_user.c.login_name,
                    app_user.c.role,
                    app_user.c.account_state,
                    app_user.c.created_at,
                ).order_by(app_user.c.created_at)
            ).mappings()
        ]


def update_account(engine, actor, target, role, account_state):
    if actor == target:
        raise ValueError("不能修改当前登录账号的角色或停用本人账号。")
    with engine.begin() as connection:
        # 锁定账号集合避免两个管理员同时停用剩余管理账号。
        rows = (
            connection.execute(
                select(app_user.c.user_id, app_user.c.role, app_user.c.account_state)
                .order_by(app_user.c.user_id)
                .with_for_update()
            )
            .mappings()
            .all()
        )
        administrator = next((r for r in rows if str(r["user_id"]) == actor), None)
        if (
            administrator is None
            or administrator["role"] != "admin"
            or administrator["account_state"] != "active"
        ):
            raise PermissionError("需要管理员权限。")
        current = next((r for r in rows if str(r["user_id"]) == target), None)
        if current is None:
            raise LookupError("账号不存在。")
        if current["role"] == role and current["account_state"] == account_state:
            return
        if current["role"] == "admin" and current["account_state"] == "active":
            if (role != "admin" or account_state != "active") and sum(
                r["role"] == "admin" and r["account_state"] == "active" for r in rows
            ) <= 1:
                raise ValueError("至少保留一位正常的管理员。")
        connection.execute(
            update(app_user)
            .where(app_user.c.user_id == target)
            .values(
                role=role,
                account_state=account_state,
                disabled_at=datetime.now(UTC) if account_state == "disabled" else None,
            )
        )
        # 角色／状态变化立即撤销旧会话，权限以重新认证后的数据库身份为准。
        connection.execute(
            update(auth_session)
            .where(auth_session.c.user_id == target, auth_session.c.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC), revocation_reason_code="ACCOUNT_ACCESS_CHANGED")
        )
