# =============================================================================
# QA Core 模块说明：backend/scripts/run_safari_browser_e2e.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
#!/usr/bin/env python3
"""使用 Safari WebDriver 完成公开合成浏览器端到端验收。

仅创建临时 SQLite、临时管理员和手工构造 CSV；不读取 .env、私有数据或现有 Pilot 服务。
运行前须在 Safari 的“开发”菜单开启“允许远程自动化”。
"""

from __future__ import annotations

import base64
import csv
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Thread
from typing import Any

import uvicorn
from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["QA_CORE_ENV"] = "test"
os.environ["QA_CORE_TESTING"] = "true"
os.environ["QA_CORE_AGENT_RUNTIME"] = "qa_core"
os.environ["RAG_PROVIDER"] = "local"
os.environ["QA_CORE_CATALOG_SOURCE"] = "bundled"

from app import main
from app.agent_runtime import runtime_from_environment
from app.auth_bootstrap import app_user, hash_password, metadata
from app.auth_service import AuthenticationService
from app.commerce import CommerceStore
from app.document_store import DocumentStore
from app.import_admission import ImportAdmissionService, PrivateImportStorage
from app.import_models import import_task
from app.memory import ConversationMemory
from app.service import EcommerceAssistant

E2E_LOGIN_NAME = "e2e.owner"
E2E_PASSWORD = "browser-e2e-only-password"
E2E_USER_ID = "00000000-0000-4000-8000-000000000099"
ELEMENT_KEY = "element-6066-11e4-a52e-4f735466cecf"


class _DelayedLocalWorkerDispatcher:
    """只验证 Web 等待/刷新：受控地转换公开合成任务状态，不处理业务事实。"""

    def __init__(self, engine) -> None:
        self.engine = engine
        self.threads: list[Thread] = []

    def dispatch(self, task_id: str) -> None:
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            connection.execute(
                import_task.update()
                .where(import_task.c.task_id == task_id, import_task.c.state == "pending")
                .values(state="completed", state_changed_at=now, finished_at=now)
            )

    def join(self) -> None:
        for thread in self.threads:
            thread.join(timeout=10)


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _write_synthetic_uploads(directory: Path) -> tuple[Path, Path]:
    product_path = directory / "products.csv"
    order_path = directory / "orders.csv"
    with product_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "product_id",
                "product_name",
                "category_name",
                "listed_price",
                "product_status",
                "department_name",
            ]
        )
        writer.writerow(["SYN-P001", "合成马克杯", "合成家居", "60.00", "在售", "合成部门"])
    with order_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "order_detail_id",
                "order_id",
                "ordered_at",
                "product_id",
                "item_quantity",
                "original_unit_price",
                "gross_sales_amount",
                "discount_amount",
                "recorded_sales_amount",
                "recorded_profit_amount",
                "order_status",
            ]
        )
        writer.writerow(
            [
                "SYN-L001",
                "SYN-O001",
                "2026-01-14T10:00:00+08:00",
                "SYN-P001",
                "1",
                "60.00",
                "60.00",
                "0.00",
                "60.00",
                "25.00",
                "已完成",
            ]
        )
    return product_path, order_path


@contextmanager
def _temporary_e2e_server():
    with tempfile.TemporaryDirectory(prefix="qa-core-browser-e2e-") as directory:
        root = Path(directory)
        private_root = root / "private"
        private_root.mkdir(mode=0o700)
        database_url = f"sqlite:///{root / 'browser-e2e.sqlite3'}"
        engine = create_engine(
            database_url,
            connect_args={"check_same_thread": False},
        )
        metadata.create_all(engine)
        with engine.begin() as connection:
            connection.execute(
                app_user.insert().values(
                    user_id=E2E_USER_ID,
                    login_name=E2E_LOGIN_NAME,
                    password_hash=hash_password(E2E_PASSWORD),
                    account_state="active",
                    failed_login_count=0,
                    locked_until=None,
                    created_at=datetime.now(UTC),
                    disabled_at=None,
                )
            )
        public_documents = DocumentStore(root / "public-knowledge")
        public_documents.add(
            "ecommerce_faq.txt",
            "公开合成售后规则：商品签收后七天内可以申请退货；"
            "申请前需要人工核验订单状态、商品情况和用户身份。".encode("utf-8"),
        )
        old_auth_service, old_import_admission, old_assistant, old_agent_runtime = (
            main.auth_service,
            main.import_admission,
            main.assistant,
            main.agent_runtime,
        )
        dispatcher = _DelayedLocalWorkerDispatcher(engine)
        auth_service = AuthenticationService(engine)
        main.auth_service = auth_service
        main.import_admission = (
            ImportAdmissionService(engine, dispatcher),
            PrivateImportStorage(private_root),
        )
        main.assistant = EcommerceAssistant(
            public_documents,
            CommerceStore(root / "public-commerce"),
            ConversationMemory(),
        )
        main.agent_runtime = runtime_from_environment(main.assistant)
        port = _free_loopback_port()
        server = uvicorn.Server(
            uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="warning")
        )
        server_thread = Thread(target=server.run, daemon=True)
        server_thread.start()
        base_url = f"http://127.0.0.1:{port}"
        try:
            _wait_for_http(base_url)
            yield base_url, _write_synthetic_uploads(root), dispatcher, auth_service
        finally:
            dispatcher.join()
            server.should_exit = True
            server_thread.join(timeout=10)
            main.auth_service, main.import_admission, main.assistant, main.agent_runtime = (
                old_auth_service,
                old_import_admission,
                old_assistant,
                old_agent_runtime,
            )
            engine.dispose()


def _wait_for_http(base_url: str) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/v1/health/live", timeout=1) as response:
                if response.status == 200:
                    return
        except urllib.error.URLError:
            time.sleep(0.1)
    raise RuntimeError("临时 QA Core 服务未能启动。")


class _SafariWebDriver:
    def __init__(self) -> None:
        self.driver = subprocess.Popen(
            ["/usr/bin/safaridriver", "-p", "4444"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.session_id: str | None = None

    def __enter__(self) -> _SafariWebDriver:
        self._wait_until_ready()
        created = self._request(
            "POST",
            "/session",
            {"capabilities": {"alwaysMatch": {"browserName": "safari"}}},
        )
        self.session_id = str(created["value"]["sessionId"])
        # Safari may restore a narrow previous window.  Browser evidence for
        # desktop-only workspace layouts must use an explicit desktop viewport.
        self._request(
            "POST",
            self._path("/window/rect"),
            {"width": 1440, "height": 960},
        )
        return self

    def __exit__(self, *_: object) -> None:
        if self.session_id is not None:
            try:
                self._request("DELETE", f"/session/{self.session_id}")
            except RuntimeError:
                pass
        self.driver.terminate()
        try:
            self.driver.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.driver.kill()

    def open(self, url: str) -> None:
        self._request("POST", self._path("/url"), {"url": url})

    def click(self, selector: str) -> None:
        self._request("POST", f"{self._path('/element')}/{self._element(selector)}/click", {})

    def type(self, selector: str, value: str) -> None:
        element = self._element(selector)
        self._request("POST", f"{self._path('/element')}/{element}/clear", {})
        self._request("POST", f"{self._path('/element')}/{element}/value", {"text": value})

    def upload(self, selector: str, path: Path) -> None:
        element = self._element(selector)
        self._request("POST", f"{self._path('/element')}/{element}/value", {"text": str(path)})

    def text(self, selector: str) -> str:
        result = self.execute(
            "return document.querySelector(arguments[0])?.innerText || '';", selector
        )
        return str(result["value"])

    def screenshot(self) -> bytes:
        result = self._request("GET", self._path("/screenshot"))
        return base64.b64decode(str(result["value"]))

    def execute(self, script: str, *args: object) -> dict[str, Any]:
        return self._request(
            "POST", self._path("/execute/sync"), {"script": script, "args": list(args)}
        )

    def wait_for_text(self, selector: str, expected: str, *, timeout: float = 15) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if expected in self.text(selector):
                return
            time.sleep(0.25)
        raise RuntimeError(f"浏览器页面没有出现预期状态：{selector}")

    def wait_for_any_text(
        self, selector: str, expected_values: tuple[str, ...], *, timeout: float = 15
    ) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if any(expected in self.text(selector) for expected in expected_values):
                return
            time.sleep(0.25)
        raise RuntimeError(f"浏览器页面没有出现预期状态：{selector}")

    def _element(self, selector: str) -> str:
        result = self._request(
            "POST", self._path("/element"), {"using": "css selector", "value": selector}
        )
        return str(result["value"][ELEMENT_KEY])

    def _path(self, suffix: str) -> str:
        if self.session_id is None:
            raise RuntimeError("Safari 会话尚未创建。")
        return f"/session/{self.session_id}{suffix}"

    def _wait_until_ready(self) -> None:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                if self._request("GET", "/status")["value"].get("ready"):
                    return
            except RuntimeError:
                time.sleep(0.2)
        raise RuntimeError("Safari 自动化驱动未就绪；请确认已开启“允许远程自动化”。")

    @staticmethod
    def _request(method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        request = urllib.request.Request(
            f"http://127.0.0.1:4444{path}",
            data=json.dumps(payload).encode("utf-8") if payload is not None else None,
            method=method,
            headers={"Content-Type": "application/json"} if payload is not None else {},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as error:
            raise RuntimeError("Safari 自动化连接失败。") from error
        if isinstance(body.get("value"), dict) and body["value"].get("error"):
            raise RuntimeError("Safari 自动化步骤失败。")
        return body


def main_e2e() -> None:
    screenshot_path = os.getenv("QA_CORE_BROWSER_SCREENSHOT", "").strip()
    screenshot_dir = os.getenv("QA_CORE_BROWSER_SCREENSHOT_DIR", "").strip()

    def save_screenshot(browser: _SafariWebDriver, name: str) -> None:
        if screenshot_dir:
            target = Path(screenshot_dir)
            target.mkdir(parents=True, exist_ok=True)
            (target / f"{name}.png").write_bytes(browser.screenshot())

    with (
        _temporary_e2e_server() as (base_url, files, dispatcher, auth_service),
        _SafariWebDriver() as browser,
    ):
        product_path, order_path = files
        browser.open(base_url)
        browser.type("#question-input", "搜索 退货")
        browser.click("#ask-question")
        browser.wait_for_text("#login-result", "请先登录管理员账号")
        browser.wait_for_text("#auth-action", "管理员登录")

        browser.type("#login-name", E2E_LOGIN_NAME)
        browser.type("#login-password", E2E_PASSWORD)
        browser.click("#login-submit")
        browser.wait_for_text("#login-result", "已登录")
        browser.wait_for_text("#auth-action", "退出登录")

        browser.click("#chat-context-toggle")
        context_open = browser.execute("return !document.querySelector('#chat-context').hidden;")
        if context_open.get("value") is not True:
            raise RuntimeError("浏览器未能展开会话状态栏。")

        browser.click('[data-view="studio"]')
        browser.wait_for_text("#studio-agents-title", "职责规范与工具权限")
        browser.wait_for_text("#studio-agent-list", "最小权限")
        browser.wait_for_any_text("#studio-result", ("Studio 已刷新", "暂时不可用"))
        save_screenshot(browser, "智能体中心")

        browser.click('[data-view="dashboard"]')
        browser.wait_for_text("#service-dashboard-title", "接口与就绪状态")
        browser.wait_for_any_text("#dashboard-window", ("刷新于", "尚未读取指标"))
        save_screenshot(browser, "运行监控")

        browser.click('[data-view="import"]')
        browser.type("#import-source-system", "public-synthetic-e2e")
        browser.type("#import-source-export-id", "browser-e2e-upload-v1")
        browser.type("#import-schema-version", "qa-core-public-example-v1")
        browser.type("#import-authorization-scope", "public-test-only")
        browser.upload("#import-product-file", product_path)
        browser.upload("#import-order-file", order_path)
        browser.execute("document.querySelector('#import-form').requestSubmit();")
        browser.wait_for_text("#import-result", "已提交")
        browser.wait_for_text("#page-title", "任务中心")
        for _ in range(10):
            browser.execute("document.querySelector('#refresh-readiness').click();")
            try:
                browser.wait_for_text("#task-list", "已完成", timeout=2)
                break
            except RuntimeError:
                continue
        else:
            dispatcher.join()
            raise RuntimeError("浏览器未观察到导入任务完成。")

        browser.click('[data-view="import"]')
        browser.execute("document.querySelector('#import-form').requestSubmit();")
        browser.wait_for_text("#import-result", "已识别为同一批次")

        browser.click('[data-view="question"]')
        browser.type("#question-input", "搜索 退货")
        browser.click("#ask-question")
        try:
            browser.wait_for_text(".evidence", "ecommerce_faq.txt")
        except RuntimeError as error:
            answer = browser.text(".answer-text")
            raise RuntimeError(f"浏览器未显示问答依据：{answer[:200]}") from error
        if screenshot_path:
            Path(screenshot_path).write_bytes(browser.screenshot())
        save_screenshot(browser, "运营问答")
        browser.click("#auth-action")
        browser.wait_for_text("#auth-action", "管理员登录")

        auth_service.session_ttl = timedelta(seconds=1)
        browser.click("#auth-action")
        browser.type("#login-name", E2E_LOGIN_NAME)
        browser.type("#login-password", E2E_PASSWORD)
        browser.click("#login-submit")
        browser.wait_for_text("#auth-action", "退出登录")
        time.sleep(2)
        browser.type("#question-input", "搜索 退货")
        browser.click("#ask-question")
        browser.wait_for_any_text(".answer-text", ("需要登录", "登录状态无效或已过期"))
        browser.wait_for_text("#auth-action", "管理员登录")

    print("Safari 浏览器边界验收通过：未登录、登录、重复提交、等待、问答来源、退出和会话过期。")


if __name__ == "__main__":
    main_e2e()
