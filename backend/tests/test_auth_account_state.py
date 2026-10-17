"""临时合成账号的锁定周期与已禁用会话回归。"""

import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.auth_bootstrap import app_user, hash_password, metadata
from app.auth_service import MAX_FAILED_LOGINS, AuthenticationError, AuthenticationService
from sqlalchemy import create_engine, select


class AuthAccountStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:")
        metadata.create_all(self.engine)
        self.now = datetime(2026, 10, 2, tzinfo=UTC)
        self.user_id = str(uuid4())
        with self.engine.begin() as connection:
            connection.execute(
                app_user.insert().values(
                    user_id=self.user_id,
                    login_name="synthetic.owner",
                    password_hash=hash_password("Synthetic-Only-2026!"),
                    account_state="active",
                    failed_login_count=0,
                    created_at=self.now,
                )
            )
        self.service = AuthenticationService(self.engine)

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_disabled_account_cannot_keep_using_its_existing_session(self) -> None:
        session = self.service.login("synthetic.owner", "Synthetic-Only-2026!", now=self.now)
        with self.engine.begin() as connection:
            connection.execute(
                app_user.update()
                .where(app_user.c.user_id == self.user_id)
                .values(
                    account_state="disabled",
                    disabled_at=self.now + timedelta(seconds=1),
                )
            )
        with self.assertRaisesRegex(AuthenticationError, "AUTH_REQUIRED"):
            self.service.authenticated_user(session.token, now=self.now + timedelta(seconds=2))

    def test_expired_lockout_starts_a_new_bounded_attempt_window(self) -> None:
        for _ in range(MAX_FAILED_LOGINS):
            with self.assertRaises(AuthenticationError):
                self.service.login("synthetic.owner", "wrong-public-password", now=self.now)
        after_lock = self.now + timedelta(minutes=16)
        with self.assertRaisesRegex(AuthenticationError, "INVALID_CREDENTIALS"):
            self.service.login("synthetic.owner", "wrong-public-password", now=after_lock)
        with self.engine.connect() as connection:
            count = connection.scalar(select(app_user.c.failed_login_count))
        self.assertEqual(count, 1)
        session = self.service.login("synthetic.owner", "Synthetic-Only-2026!", now=after_lock)
        self.assertEqual(
            self.service.authenticated_user(session.token, now=after_lock), self.user_id
        )
