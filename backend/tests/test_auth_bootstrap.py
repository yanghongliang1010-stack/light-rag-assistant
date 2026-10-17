# =============================================================================
# QA Core 模块说明：backend/tests/test_auth_bootstrap.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from app.auth_bootstrap import (
    AUTH_FOUNDATION_REVISION,
    PUBLIC_REGISTRATION_ENABLED,
    AdminBootstrapError,
    app_user,
    auth_session,
    create_initial_admin,
    database_is_at_auth_foundation,
    hash_password,
    metadata,
    normalize_login_name,
    password_matches,
)
from app.auth_service import (
    MAX_FAILED_LOGINS,
    AuthenticationError,
    AuthenticationService,
    service_from_environment,
)
from app.main import account_profile, app, update_account_preferences
from app.schemas import AccountPreferenceUpdateRequest
from fastapi import HTTPException
from sqlalchemy import create_engine, select

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = BACKEND_ROOT.parent


class AuthBootstrapTests(unittest.TestCase):
    def test_pilot_without_database_configuration_fails_closed(self) -> None:
        with (
            patch("app.auth_service.load_dotenv"),
            patch.dict(
                os.environ,
                {
                    "QA_CORE_ENV": "pilot",
                    "QA_CORE_TESTING": "false",
                    "QA_CORE_DATABASE_URL": "",
                },
                clear=False,
            ),
            self.assertRaisesRegex(RuntimeError, "PILOT_DATABASE_URL_REQUIRED_FOR_AUTH"),
        ):
            service_from_environment()

    def test_login_name_is_normalized_and_rejects_untrusted_identifiers(self) -> None:
        self.assertEqual(normalize_login_name("  Owner.Admin  "), "owner.admin")
        for invalid_login_name in ("ab", "owner@example.com", "13800138000", "owner name"):
            with self.assertRaises(AdminBootstrapError):
                normalize_login_name(invalid_login_name)

    def test_password_hash_is_argon2id_and_does_not_match_wrong_password(self) -> None:
        password_hash = hash_password("synthetic-passphrase")

        self.assertTrue(password_hash.startswith("$argon2id$"))
        self.assertTrue(password_matches(password_hash, "synthetic-passphrase"))
        self.assertFalse(password_matches(password_hash, "wrong-synthetic-passphrase"))

    def test_invalid_login_name_is_treated_as_failed_authentication(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        service = AuthenticationService(engine)
        with self.assertRaisesRegex(AuthenticationError, "INVALID_CREDENTIALS"):
            service.login("13800138000", "synthetic-passphrase")

    def test_registration_is_not_enabled_or_exposed_as_an_api_route(self) -> None:
        routes = {route.path for route in app.routes}

        self.assertFalse(PUBLIC_REGISTRATION_ENABLED)
        self.assertNotIn("/register", routes)
        self.assertNotIn("/api/v1/register", routes)
        self.assertTrue(
            {
                "/api/v1/auth/login",
                "/api/v1/auth/logout",
                "/api/v1/auth/me",
                "/api/v1/auth/profile",
                "/api/v1/auth/profile/preferences",
            }
            <= routes
        )

    def test_admin_cli_rejects_non_pilot_before_prompting_for_a_password(self) -> None:
        environment = {
            **os.environ,
            "QA_CORE_ENV": "test",
            "QA_CORE_TESTING": "true",
            "QA_CORE_EXTERNAL_AI_ENABLED": "false",
        }
        result = subprocess.run(
            [
                sys.executable,
                str(BACKEND_ROOT / "scripts" / "qa_core_admin.py"),
                "init",
                "--environment",
                "pilot",
                "--login-name",
                "owner.admin",
                "--confirm-create-admin",
            ],
            capture_output=True,
            check=False,
            env=environment,
            text=True,
        )

        self.assertEqual(result.returncode, 2)
        self.assertIn("仅允许 QA_CORE_ENV=pilot", result.stderr)
        self.assertNotIn("密码", result.stdout)

    def test_initial_admin_can_only_be_created_once_in_an_empty_migrated_database(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        metadata.create_all(engine)
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO alembic_version (version_num) VALUES (?)", (AUTH_FOUNDATION_REVISION,)
            )
            user_id = create_initial_admin(
                connection,
                login_name="owner.admin",
                password="synthetic-passphrase",
            )
            stored_user = connection.execute(select(app_user)).mappings().one()
            self.assertEqual(stored_user["user_id"], user_id)
            self.assertEqual(stored_user["login_name"], "owner.admin")
            self.assertTrue(stored_user["password_hash"].startswith("$argon2id$"))
            with self.assertRaisesRegex(AdminBootstrapError, "不是空的"):
                create_initial_admin(
                    connection,
                    login_name="second.owner",
                    password="another-synthetic-passphrase",
                )

    def test_login_logout_and_failure_limit_use_only_token_digests(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        metadata.create_all(engine)
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE alembic_version (version_num VARCHAR(64) NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO alembic_version (version_num) VALUES (?)", (AUTH_FOUNDATION_REVISION,)
            )
            create_initial_admin(
                connection,
                login_name="owner.admin",
                password="synthetic-passphrase",
            )

        service = AuthenticationService(engine, session_ttl=timedelta(minutes=1))
        now = datetime(2026, 8, 24, tzinfo=UTC)
        for _ in range(MAX_FAILED_LOGINS - 1):
            with self.assertRaisesRegex(AuthenticationError, "INVALID_CREDENTIALS"):
                service.login("owner.admin", "wrong-synthetic-passphrase", now=now)
        with self.assertRaisesRegex(AuthenticationError, "LOGIN_TEMPORARILY_LOCKED"):
            service.login("owner.admin", "wrong-synthetic-passphrase", now=now)
        with self.assertRaisesRegex(AuthenticationError, "LOGIN_TEMPORARILY_LOCKED"):
            service.login("owner.admin", "synthetic-passphrase", now=now)

        session = service.login(
            "owner.admin",
            "synthetic-passphrase",
            now=now + timedelta(minutes=16),
        )
        self.assertEqual(
            service.authenticated_user(session.token, now=now + timedelta(seconds=1)),
            session.user_id,
        )
        with engine.connect() as connection:
            stored_digest = connection.execute(select(auth_session.c.token_digest)).scalar_one()
        self.assertNotEqual(stored_digest, session.token)
        with self.assertRaisesRegex(AuthenticationError, "AUTH_REQUIRED"):
            service.authenticated_user(session.token, now=now + timedelta(minutes=18))
        service.logout(session.token, now=now + timedelta(minutes=16, seconds=2))
        with self.assertRaisesRegex(AuthenticationError, "AUTH_REQUIRED"):
            service.authenticated_user(session.token, now=now + timedelta(minutes=16, seconds=3))

    def test_account_profile_persists_only_low_risk_display_preferences(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        metadata.create_all(engine)
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE alembic_version (version_num VARCHAR(64) NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO alembic_version (version_num) VALUES (?)", (AUTH_FOUNDATION_REVISION,)
            )
            user_id = create_initial_admin(
                connection,
                login_name="owner.admin",
                password="synthetic-passphrase",
            )

        service = AuthenticationService(engine)
        initial = service.account_profile(user_id)
        self.assertEqual(initial.login_name, "owner.admin")
        self.assertEqual(initial.language, "system")
        self.assertEqual(initial.theme, "system")
        self.assertFalse(initial.email_configured)
        self.assertFalse(initial.phone_configured)
        self.assertFalse(initial.wechat_bound)
        self.assertNotIn("password", initial.__dict__)

        updated = service.update_account_preferences(
            user_id,
            language="zh-CN",
            theme="dark",
        )
        self.assertEqual(updated.language, "zh-CN")
        self.assertEqual(updated.theme, "dark")
        self.assertEqual(updated.preference_persistence, "postgresql_persisted")

    def test_account_profile_api_reads_only_current_session_and_requires_csrf_to_write(
        self,
    ) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        metadata.create_all(engine)
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE alembic_version (version_num VARCHAR(64) NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO alembic_version (version_num) VALUES (?)", (AUTH_FOUNDATION_REVISION,)
            )
            create_initial_admin(
                connection,
                login_name="owner.admin",
                password="synthetic-passphrase",
            )
        service = AuthenticationService(engine)
        session = service.login("owner.admin", "synthetic-passphrase")
        request = type(
            "RequestStub",
            (),
            {
                "cookies": {"qa_core_session": session.token, "qa_core_csrf": "csrf-token"},
                "headers": {"X-CSRF-Token": "csrf-token"},
            },
        )()

        with patch("app.main.auth_service", service):
            profile = account_profile(request)
            updated = update_account_preferences(
                AccountPreferenceUpdateRequest(language="zh-CN", theme="light"), request
            )

        self.assertEqual(profile.user_id, session.user_id)
        self.assertEqual(profile.login_name, "owner.admin")
        self.assertEqual(updated.language, "zh-CN")
        self.assertEqual(updated.theme, "light")

        no_csrf_request = type(
            "RequestStub",
            (),
            {"cookies": {"qa_core_session": session.token}, "headers": {}},
        )()
        with patch("app.main.auth_service", service), self.assertRaises(HTTPException) as context:
            update_account_preferences(
                AccountPreferenceUpdateRequest(language="system", theme="dark"), no_csrf_request
            )
        self.assertEqual(context.exception.status_code, 403)

    def test_alembic_upgrade_keeps_auth_foundation_available_at_current_head(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "auth-test.sqlite3"
            config = Config(str(REPOSITORY_ROOT / "alembic.ini"))
            config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
            command.upgrade(config, "head")

            engine = create_engine(f"sqlite:///{database_path}")
            with engine.connect() as connection:
                self.assertTrue(database_is_at_auth_foundation(connection))
                self.assertEqual(
                    connection.exec_driver_sql(
                        "SELECT version_num FROM alembic_version"
                    ).scalar_one(),
                    # 原迁移头："0040_external_sync"
                    # 旧迁移头："0041_creative_workspace"
                    "0042_account_access_history",
                )
                foreign_keys = (
                    connection.exec_driver_sql("PRAGMA foreign_key_list('assistant_feedback')")
                    .mappings()
                    .all()
                )
                self.assertTrue(
                    any(
                        row["table"] == "question_execution"
                        and row["from"] == "execution_id"
                        and row["to"] == "execution_id"
                        for row in foreign_keys
                    )
                )
                agent_columns = {
                    row["name"]
                    for row in connection.exec_driver_sql("PRAGMA table_info('agent_definition')")
                    .mappings()
                    .all()
                }
                self.assertIn("skill_names", agent_columns)
                run_columns = {
                    row["name"]
                    for row in connection.exec_driver_sql("PRAGMA table_info('agent_run')")
                    .mappings()
                    .all()
                }
                self.assertIn("execution_agent_key", run_columns)
                release_columns = {
                    row["name"]
                    for row in connection.exec_driver_sql(
                        "PRAGMA table_info('agent_release_candidate')"
                    )
                    .mappings()
                    .all()
                }
                self.assertIn("reviewed_contract_ref", release_columns)
                self.assertIn("effective_from", release_columns)
                document_version_columns = {
                    row["name"]
                    for row in connection.exec_driver_sql(
                        "PRAGMA table_info('knowledge_document_version')"
                    )
                    .mappings()
                    .all()
                }
                self.assertIn("content_md5", document_version_columns)
                tables = {
                    row[0]
                    for row in connection.exec_driver_sql(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    )
                }
                self.assertTrue(
                    {
                        "operational_metric_point",
                        "operational_alert",
                        "operational_improvement_candidate",
                    }
                    <= tables
                )
                self.assertIn("app_user_preference", tables)

    def test_alembic_can_upgrade_and_rollback_from_the_backup_baseline(self) -> None:
        """旧的 0002 备份必须能跨越较长 revision ID 安全升级和回退。"""
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "baseline-upgrade.sqlite3"
            config = Config(str(REPOSITORY_ROOT / "alembic.ini"))
            config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")

            command.upgrade(config, "0002_auth_sessions_lockout")
            command.upgrade(config, "head")
            command.downgrade(config, "0002_auth_sessions_lockout")

            engine = create_engine(f"sqlite:///{database_path}")
            with engine.connect() as connection:
                self.assertEqual(
                    connection.exec_driver_sql(
                        "SELECT version_num FROM alembic_version"
                    ).scalar_one(),
                    "0002_auth_sessions_lockout",
                )


if __name__ == "__main__":
    unittest.main()
