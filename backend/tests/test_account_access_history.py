"""公开合成：无邮箱注册、角色边界、本人历史、重开数据库与并发版本。"""

import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
from app import main
from app.account_access import update_account
from app.account_history import AccountHistory
from app.auth_bootstrap import app_user, create_initial_admin, password_matches
from app.auth_service import AuthenticationService
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select

PASSWORD = "Synthetic-Only-2026!"


class AccountAccessHistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="qa-account-synthetic-")
        self.url = "sqlite:///" + str(Path(self.tmp.name) / "accounts.db")
        config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        config.set_main_option(
            "script_location", str(Path(__file__).resolve().parents[1] / "migrations")
        )
        config.set_main_option("sqlalchemy.url", self.url)
        command.upgrade(config, "head")
        self.engine = create_engine(self.url, connect_args={"check_same_thread": False})
        with self.engine.begin() as c:
            self.admin_id = create_initial_admin(c, login_name="synthetic.owner", password=PASSWORD)
        self.auth_patch = patch.object(main, "auth_service", AuthenticationService(self.engine))
        self.auth_patch.start()
        self.env_patch = patch.dict("os.environ", {"QA_CORE_PUBLIC_REGISTRATION_ENABLED": "true"})
        self.env_patch.start()
        self.clients = []

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.env_patch.stop()
        self.auth_patch.stop()
        self.engine.dispose()
        self.tmp.cleanup()

    def client(self):
        client = TestClient(main.app)
        self.clients.append(client)
        return client

    def csrf(self, client):
        return {"X-CSRF-Token": client.cookies.get("qa_core_csrf", "")}

    def register(self, name="synthetic.user"):
        c = self.client()
        config = c.get("/api/v1/auth/registration/status").json()
        self.assertTrue(config["available"])
        self.assertEqual(config["registration_mode"], "account_password")
        response = c.post(
            "/api/v1/auth/accounts",
            headers=self.csrf(c),
            json=dict(
                login_name=name,
                password=PASSWORD,
                password_confirmation=PASSWORD,
                terms_accepted=True,
                terms_version=config["terms_version"],
            ),
        )
        self.assertEqual(response.status_code, 201, response.text)
        return c, response.json()["user_id"]

    def workspace(self, title="公开合成个人问题"):
        key = "web-" + str(uuid4())
        return {
            "currentSessionId": key,
            "sessions": [
                {
                    "id": key,
                    "title": title,
                    "customTitle": "",
                    "draft": "",
                    "createdAt": "2026-10-13T00:00:00Z",
                    "updatedAt": "2026-10-13T00:00:00Z",
                    "outputFormat": "auto",
                    "turns": [
                        {
                            "id": str(uuid4()),
                            "question": title,
                            "answer": "公开合成回答",
                            "status": "complete",
                        }
                    ],
                }
            ],
        }

    def test_account_password_registration_is_database_persisted_and_never_admin(self):
        client, uid = self.register()
        self.assertEqual(client.get("/api/v1/auth/me").json()["role"], "user")
        self.assertEqual(
            client.get("/api/v1/auth/profile").json()["identity_state"], "registered_account"
        )
        with self.engine.connect() as c:
            row = c.execute(select(app_user).where(app_user.c.user_id == uid)).mappings().one()
        self.assertIsNone(row["email"])
        self.assertEqual(row["role"], "user")
        self.assertNotEqual(row["password_hash"], PASSWORD)
        self.assertTrue(password_matches(row["password_hash"], PASSWORD))
        reopened = create_engine(self.url)
        self.assertEqual(
            AuthenticationService(reopened).login("synthetic.user", PASSWORD).user_id, uid
        )
        reopened.dispose()

    def test_registration_rejects_role_injection_mismatch_terms_and_missing_csrf(self):
        client = self.client()
        config = client.get("/api/v1/auth/registration/status").json()
        body = dict(
            login_name="synthetic.inject",
            password=PASSWORD,
            password_confirmation=PASSWORD,
            terms_accepted=True,
            terms_version=config["terms_version"],
        )
        self.assertEqual(client.post("/api/v1/auth/accounts", json=body).status_code, 403)
        self.assertEqual(
            client.post(
                "/api/v1/auth/accounts", headers=self.csrf(client), json=body | {"role": "admin"}
            ).status_code,
            422,
        )
        self.assertEqual(
            client.post(
                "/api/v1/auth/accounts",
                headers=self.csrf(client),
                json=body | {"password_confirmation": PASSWORD + "x"},
            ).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                "/api/v1/auth/accounts",
                headers=self.csrf(client),
                json=body | {"terms_accepted": False},
            ).status_code,
            400,
        )
        with self.engine.connect() as c:
            self.assertEqual(len(c.execute(select(app_user.c.user_id)).all()), 1)

    def test_duplicate_username_rejected(self):
        self.register()
        c = self.client()
        cfg = c.get("/api/v1/auth/registration/status").json()
        response = c.post(
            "/api/v1/auth/accounts",
            headers=self.csrf(c),
            json=dict(
                login_name="synthetic.user",
                password=PASSWORD,
                password_confirmation=PASSWORD,
                terms_accepted=True,
                terms_version=cfg["terms_version"],
            ),
        )
        self.assertEqual(response.status_code, 409)

    def test_user_cannot_read_or_call_admin_functions(self):
        c, uid = self.register()
        for path in [
            "/api/v1/admin/accounts",
            "/api/v1/admin/observability/cache",
            "/api/v1/agents",
        ]:
            self.assertEqual(c.get(path).status_code, 403, path)
        for path in ["/api/v1/external/connections", "/api/v1/knowledge-bases"]:
            self.assertNotEqual(c.get(path).status_code, 403, path)
        self.assertEqual(
            c.patch(
                "/api/v1/admin/accounts/" + uid,
                headers=self.csrf(c),
                json={"role": "admin", "account_state": "active"},
            ).status_code,
            403,
        )

    def test_admin_directory_and_changes_never_return_passwords_and_revoke_session(self):
        user, uid = self.register()
        admin = self.client()
        self.assertEqual(
            admin.post(
                "/api/v1/auth/login", json={"login_name": "synthetic.owner", "password": PASSWORD}
            ).status_code,
            200,
        )
        rows = admin.get("/api/v1/admin/accounts").json()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all("password_hash" not in r and "email" not in r for r in rows))
        unchanged = admin.patch(
            "/api/v1/admin/accounts/" + uid,
            headers=self.csrf(admin),
            json={"role": "user", "account_state": "active"},
        )
        self.assertEqual(unchanged.status_code, 200)
        self.assertEqual(user.get("/api/v1/auth/me").status_code, 200)
        response = admin.patch(
            "/api/v1/admin/accounts/" + uid,
            headers=self.csrf(admin),
            json={"role": "admin", "account_state": "active"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(user.get("/api/v1/auth/me").status_code, 401)
        self.assertEqual(
            user.post(
                "/api/v1/auth/login", json={"login_name": "synthetic.user", "password": PASSWORD}
            ).json()["role"],
            "admin",
        )
        self.assertEqual(
            admin.patch(
                "/api/v1/admin/accounts/" + self.admin_id,
                headers=self.csrf(admin),
                json={"role": "user", "account_state": "disabled"},
            ).status_code,
            409,
        )

    def test_personal_history_isolated_and_reopens_after_logout_database_restart(self):
        a, uid = self.register("synthetic.first")
        b, other = self.register("synthetic.second")
        workspace = self.workspace()
        self.assertEqual(
            a.put(
                "/api/v1/auth/history",
                headers=self.csrf(a),
                json={"workspace": workspace, "revision": 0},
            ).status_code,
            200,
        )
        self.assertEqual(b.get("/api/v1/auth/history?user_id=" + uid).json()["workspace"], None)
        self.assertEqual(
            b.put(
                "/api/v1/auth/history",
                headers=self.csrf(b),
                json={"workspace": workspace, "revision": 0, "user_id": uid},
            ).status_code,
            422,
        )
        self.assertEqual(a.post("/api/v1/auth/logout", headers=self.csrf(a)).status_code, 204)
        reopened = create_engine(self.url)
        self.assertEqual(AccountHistory(reopened).load(uid)["workspace"], workspace)
        self.assertIsNone(AccountHistory(reopened).load(other)["workspace"])
        reopened.dispose()
        self.assertEqual(
            a.post(
                "/api/v1/auth/login", json={"login_name": "synthetic.first", "password": PASSWORD}
            ).status_code,
            200,
        )
        self.assertEqual(a.get("/api/v1/auth/history").json()["workspace"], workspace)

    def test_history_rejects_stale_revision_invalid_snapshot_credentials_and_csrf(self):
        c, uid = self.register()
        w = self.workspace()
        self.assertEqual(
            c.put("/api/v1/auth/history", json={"workspace": w, "revision": 0}).status_code, 403
        )
        self.assertEqual(
            c.put(
                "/api/v1/auth/history", headers=self.csrf(c), json={"workspace": w, "revision": 0}
            ).status_code,
            200,
        )
        self.assertEqual(
            c.put(
                "/api/v1/auth/history",
                headers=self.csrf(c),
                json={"workspace": self.workspace("其他页面"), "revision": 0},
            ).status_code,
            409,
        )
        bad = copy.deepcopy(w)
        bad["sessions"][0]["password"] = "never-store"
        self.assertEqual(
            c.put(
                "/api/v1/auth/history", headers=self.csrf(c), json={"workspace": bad, "revision": 1}
            ).status_code,
            422,
        )
        self.assertEqual(AccountHistory(self.engine).load(uid)["workspace"], w)

    def test_last_admin_cannot_be_disabled(self):
        _, uid = self.register()
        with self.assertRaises(PermissionError):
            update_account(self.engine, uid, self.admin_id, "user", "disabled")
