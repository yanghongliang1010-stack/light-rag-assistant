"""公开合成注册合同；邮件函数被本机测试信箱替代，不连接SMTP。"""

import unittest
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch

from app.auth_bootstrap import app_user, auth_registration_challenge
from app.auth_registration import (
    TERMS_VERSION,
    RegistrationError,
    RegistrationService,
    RegistrationSettings,
)
from app.auth_service import AuthenticationService
from sqlalchemy import func, select
from tests import test_catalog as catalogue_fixture


class RegistrationTests(unittest.TestCase):
    setUp = catalogue_fixture.CatalogTests.setUp
    tearDown = catalogue_fixture.CatalogTests.tearDown

    def registration(self):
        return RegistrationService(
            self.engine,
            settings=RegistrationSettings(
                enabled=True,
                ready=True,
                secret=b"public-synthetic-test-secret-at-least-32",
                smtp_host="127.0.0.1",
                smtp_port=1026,
                smtp_username="synthetic",
                smtp_password="unused",
                sender="synthetic@example.invalid",
                use_ssl=False,
                starttls=False,
            ),
        )

    def send(self, service, email="new@example.invalid"):
        with patch("app.auth_registration._send_email") as sender:
            service.send_code(email, "synthetic-client", now=self.now)
            return sender.call_args.args[2]

    def register(self, service, verification_code, **overrides):
        fields = dict(
            login_name="new.synthetic",
            email="new@example.invalid",
            password="Synthetic-Only-2026!",
            password_confirmation="Synthetic-Only-2026!",
            code=verification_code,
            terms_accepted=True,
            terms_version=TERMS_VERSION,
            now=self.now,
        )
        fields.update(overrides)
        return service.register(**fields)

    def count(self):
        with self.engine.connect() as c:
            return c.scalar(select(func.count()).select_from(app_user))

    def test_registration_creates_account_and_login_session(self):
        service = self.registration()
        code = self.send(service)
        session = self.register(service, code)
        self.assertEqual(
            AuthenticationService(self.engine).authenticated_user(session.token), session.user_id
        )
        self.assertEqual(
            AuthenticationService(self.engine)
            .login("new.synthetic", "Synthetic-Only-2026!")
            .user_id,
            session.user_id,
        )
        self.assertEqual(self.count(), 2)
        with self.engine.connect() as c:
            challenge = c.execute(select(auth_registration_challenge)).mappings().one()
            self.assertIsNotNone(challenge["consumed_at"])
            self.assertNotEqual(challenge["code_digest"], code)

    def test_each_invalid_form_blocks_account_creation(self):
        service = self.registration()
        code = self.send(service)
        for invalid in (
            {"terms_accepted": False},
            {"terms_version": "old"},
            {"password_confirmation": "different"},
            {"password": "short", "password_confirmation": "short"},
            {"email": "bad"},
            {"code": "12345"},
            {"login_name": ""},
        ):
            with self.subTest(invalid=tuple(invalid)):
                with self.assertRaises(RegistrationError):
                    self.register(service, code, **invalid)
                self.assertEqual(self.count(), 1)
        self.register(service, code)

    def test_code_cannot_be_reused(self):
        service = self.registration()
        code = self.send(service)
        self.register(service, code)
        with self.assertRaises(RegistrationError):
            self.register(service, code, login_name="another.synthetic")
        self.assertEqual(self.count(), 2)

    def test_expired_code_is_rejected(self):
        service = self.registration()
        code = self.send(service)
        with self.assertRaises(RegistrationError):
            self.register(service, code, now=self.now + timedelta(minutes=11))
        self.assertEqual(self.count(), 1)

    def test_five_wrong_attempts_lock_challenge(self):
        service = self.registration()
        code = self.send(service)
        wrong = ("1" if code[0] != "1" else "2") + code[1:]
        for _ in range(5):
            with self.assertRaises(RegistrationError):
                self.register(service, wrong)
        with self.assertRaises(RegistrationError):
            self.register(service, code)
        self.assertEqual(self.count(), 1)

    def test_resend_cooldown_is_enforced(self):
        service = self.registration()
        self.send(service)
        with patch("app.auth_registration._send_email") as sender:
            result = service.send_code(
                "new@example.invalid", "synthetic-client", now=self.now + timedelta(seconds=5)
            )
            self.assertGreater(result.retry_after_seconds, 0)
            sender.assert_not_called()

    def test_smtp_failure_rolls_back_challenge(self):
        service = self.registration()
        with patch("app.auth_registration._send_email", side_effect=OSError("synthetic-smtp-down")):
            with self.assertRaises(RegistrationError):
                service.send_code("new@example.invalid", "synthetic-client", now=self.now)
        with self.engine.connect() as c:
            self.assertEqual(
                c.scalar(select(func.count()).select_from(auth_registration_challenge)), 0
            )
        self.assertEqual(self.count(), 1)

    def test_disabled_registration_never_sends_or_creates(self):
        service = self.registration()
        service.settings = replace(service.settings, ready=False, enabled=False)
        with patch("app.auth_registration._send_email") as sender:
            with self.assertRaises(RegistrationError):
                service.send_code("new@example.invalid", "synthetic-client", now=self.now)
            with self.assertRaises(RegistrationError):
                self.register(service, "123456")
            sender.assert_not_called()
        self.assertEqual(self.count(), 1)

    def test_duplicate_name_does_not_consume_valid_challenge(self):
        service = self.registration()
        code = self.send(service)
        with self.assertRaises(RegistrationError):
            self.register(service, code, login_name="synthetic.owner")
        self.assertEqual(self.count(), 1)
        self.register(service, code)
