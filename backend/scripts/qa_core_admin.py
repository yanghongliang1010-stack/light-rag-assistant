# =============================================================================
# QA Core 模块说明：backend/scripts/qa_core_admin.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
#!/usr/bin/env python3
"""仅本机交互式预置唯一管理员；不提供注册或密码参数。"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.auth_bootstrap import (
    AdminBootstrapError,
    create_initial_admin,
    database_is_at_auth_foundation,
)
from app.runtime_reliability import create_runtime_engine


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="预置 QA Core 唯一管理员账号。")
    subcommands = parser.add_subparsers(dest="command", required=True)
    init_parser = subcommands.add_parser("init", help="仅在空的已迁移 Pilot 库中创建管理员")
    init_parser.add_argument("--environment", required=True, choices=["pilot"])
    init_parser.add_argument("--login-name", required=True)
    init_parser.add_argument("--confirm-create-admin", action="store_true")
    arguments = parser.parse_args(argv)

    if arguments.command != "init" or not arguments.confirm_create_admin:
        return _reject("必须显式传入 --confirm-create-admin。")
    try:
        database_url = _validated_pilot_database_url(arguments.environment)
        engine = create_runtime_engine(database_url)
        with engine.connect() as connection:
            if not database_is_at_auth_foundation(connection):
                return _reject("数据库未处于管理员基础迁移版本。")
        password = getpass.getpass("管理员密码：")
        confirmation = getpass.getpass("再次输入管理员密码：")
        if password != confirmation:
            return _reject("两次密码输入不一致。")
        with engine.begin() as connection:
            create_initial_admin(connection, login_name=arguments.login_name, password=password)
    except AdminBootstrapError as error:
        return _reject(str(error))
    except Exception:
        return _reject("管理员初始化无法完成；请检查受控 Pilot 配置和迁移状态。")

    print("管理员已预置。")
    return 0


def _validated_pilot_database_url(environment: str) -> str:
    if environment != "pilot" or os.getenv("QA_CORE_ENV") != "pilot":
        raise AdminBootstrapError("仅允许 QA_CORE_ENV=pilot 的本机初始化。")
    if os.getenv("QA_CORE_TESTING", "false").lower() == "true":
        raise AdminBootstrapError("测试模式不能初始化管理员。")
    if os.getenv("QA_CORE_EXTERNAL_AI_ENABLED", "false").lower() != "false":
        raise AdminBootstrapError("Pilot 初始化要求外部 AI 保持禁用。")
    database_url = os.getenv("QA_CORE_DATABASE_URL", "")
    if not database_url:
        raise AdminBootstrapError("缺少受控 Pilot 数据库配置。")
    parsed_url = make_url(database_url)
    if parsed_url.drivername != "postgresql+psycopg" or parsed_url.host not in {"127.0.0.1", "::1"}:
        raise AdminBootstrapError("管理员初始化只允许本机回环 PostgreSQL。")
    return database_url


def _reject(reason: str) -> int:
    print(f"管理员未预置：{reason}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
