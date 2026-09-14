import os
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select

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
from app.auth_service import MAX_FAILED_LOGINS, AuthenticationError, AuthenticationService
from app.main import app

ROOT = Path(__file__).resolve().parents[1]


class AuthBootstrapTests(unittest.TestCase):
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
        self.assertTrue({"/api/v1/auth/login", "/api/v1/auth/logout", "/api/v1/auth/me"} <= routes)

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
                str(ROOT / "scripts" / "qa_core_admin.py"),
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

    def test_alembic_upgrade_keeps_auth_foundation_available_at_current_head(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "auth-test.sqlite3"
            config = Config(str(ROOT / "alembic.ini"))
            config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
            command.upgrade(config, "head")

            engine = create_engine(f"sqlite:///{database_path}")
            with engine.connect() as connection:
                self.assertTrue(database_is_at_auth_foundation(connection))
                self.assertEqual(
                    connection.exec_driver_sql(
                        "SELECT version_num FROM alembic_version"
                    ).scalar_one(),
                    "0029_product_inventory_tool_registration",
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

    def test_alembic_can_upgrade_and_rollback_from_the_backup_baseline(self) -> None:
        """旧的 0002 备份必须能跨越较长 revision ID 安全升级和回退。"""
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "baseline-upgrade.sqlite3"
            config = Config(str(ROOT / "alembic.ini"))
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
