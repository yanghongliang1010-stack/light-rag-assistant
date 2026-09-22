# =============================================================================
# QA Core 模块说明：backend/scripts/run_kb_http_acceptance.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
#!/usr/bin/env python3
"""受控本机 HTTP 验收：授权知识库发布、版本查看与问答检索闭环。

只创建临时 SQLite、临时管理员与手工构造的公开合成资料；不读取 .env、
私有数据或现有 Pilot 服务。覆盖登录门禁、CSRF 发布、版本摘要查看和
问答检索来源/版本凭证，最后输出安全摘要，不打印资料正文。
"""

from __future__ import annotations

import http.cookiejar
import json
import socket
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Thread

import uvicorn
from app import main
from app.agent_runtime import runtime_from_environment
from app.auth_bootstrap import app_user, hash_password, metadata
from app.auth_service import AuthenticationService
from app.commerce import CommerceStore
from app.document_store import DocumentStore
from app.knowledge_store import (
    RETRIEVAL_CONTRACT_VERSION,
    DatabaseAuthorizedRagService,
    KnowledgeBasePublisher,
)
from app.memory import ConversationMemory
from app.service import EcommerceAssistant
from app.web_security import CSRF_COOKIE_NAME
from sqlalchemy import create_engine

ACCEPTANCE_LOGIN_NAME = "kb.acceptance"
ACCEPTANCE_PASSWORD = "kb-acceptance-only-password"
ACCEPTANCE_USER_ID = "00000000-0000-4000-8000-000000000101"
KB_VERSION_KEY = "kb-http-acceptance-v1"
KB_DOCUMENT_NAME = "after-sales-policy-synthetic-v1"
KB_DOCUMENT_KIND = "POLICY"
KB_AUTHORIZATION = "public-synthetic-acceptance-v1"
KB_DOCUMENT_TEXT = (
    "公开合成售后规则：商品签收后七天内可以申请无理由退货；"
    "申请前需要人工核验订单状态、商品情况和用户身份。"
)


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


@contextmanager
def _temporary_kb_server():
    with tempfile.TemporaryDirectory(prefix="qa-core-kb-acceptance-") as directory:
        root = Path(directory)
        database_url = f"sqlite:///{root / 'kb-acceptance.sqlite3'}"
        engine = create_engine(database_url, connect_args={"check_same_thread": False})
        metadata.create_all(engine)
        with engine.begin() as connection:
            connection.execute(
                app_user.insert().values(
                    user_id=ACCEPTANCE_USER_ID,
                    login_name=ACCEPTANCE_LOGIN_NAME,
                    password_hash=hash_password(ACCEPTANCE_PASSWORD),
                    account_state="active",
                    failed_login_count=0,
                    locked_until=None,
                    created_at=datetime.now(UTC),
                    disabled_at=None,
                )
            )
        rag = DatabaseAuthorizedRagService(engine)
        assistant = EcommerceAssistant(
            DocumentStore(root / "public-knowledge"),
            CommerceStore(root / "public-commerce"),
            ConversationMemory(),
            authorized_rag=rag,
        )
        previous = (
            main.auth_service,
            main.knowledge_publisher,
            main.assistant,
            main.agent_runtime,
        )
        main.auth_service = AuthenticationService(engine)
        main.knowledge_publisher = KnowledgeBasePublisher(engine)
        main.assistant = assistant
        main.agent_runtime = runtime_from_environment(assistant)
        port = _free_loopback_port()
        server = uvicorn.Server(
            uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="warning")
        )
        server_thread = Thread(target=server.run, daemon=True)
        server_thread.start()
        base_url = f"http://127.0.0.1:{port}"
        try:
            _wait_for_http(base_url)
            yield base_url
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)
            (
                main.auth_service,
                main.knowledge_publisher,
                main.assistant,
                main.agent_runtime,
            ) = previous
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


class _HttpClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def request(
        self, method: str, path: str, payload: dict | None = None, *, csrf: bool = False
    ) -> tuple[int, dict]:
        headers = {"Content-Type": "application/json"}
        if csrf:
            cookie = next((c for c in self.jar if c.name == CSRF_COOKIE_NAME), None)
            if cookie is None:
                raise RuntimeError("CSRF Cookie 缺失。")
            headers["X-CSRF-Token"] = cookie.value
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8") if payload is not None else None,
            method=method,
            headers=headers,
        )
        try:
            with self.opener.open(request, timeout=15) as response:
                body = response.read()
                parsed = json.loads(body.decode("utf-8")) if body else {}
                return response.status, parsed
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", "replace")
            try:
                return error.code, json.loads(body) if body else {}
            except json.JSONDecodeError:
                return error.code, {"detail": body[:200]}
        except urllib.error.URLError as error:
            raise RuntimeError("本机 HTTP 请求失败。") from error


def main_acceptance() -> None:
    with _temporary_kb_server() as base_url:
        client = _HttpClient(base_url)

        status, _ = client.request("GET", "/api/v1/health/live")
        assert status == 200, "存活端点异常。"

        status, _ = client.request("GET", "/api/v1/knowledge-bases")
        assert status == 401, "未登录访问知识库列表应被拒绝。"

        status, login = client.request(
            "POST",
            "/api/v1/auth/login",
            {"login_name": ACCEPTANCE_LOGIN_NAME, "password": ACCEPTANCE_PASSWORD},
        )
        assert status == 200 and login.get("user_id") == ACCEPTANCE_USER_ID, "登录失败。"

        status, published = client.request(
            "POST",
            "/api/v1/knowledge-bases",
            {
                "version_key": KB_VERSION_KEY,
                "documents": [
                    {
                        "source_name": KB_DOCUMENT_NAME,
                        "document_kind": KB_DOCUMENT_KIND,
                        "text": KB_DOCUMENT_TEXT,
                        "authorization_scope_ref": KB_AUTHORIZATION,
                    }
                ],
            },
            csrf=True,
        )
        assert status == 201, f"发布应返回 201，实际 {status}：{published}"
        assert published.get("version_key") == KB_VERSION_KEY
        assert published.get("document_count") == 1

        status, versions = client.request("GET", "/api/v1/knowledge-bases")
        assert status == 200, "版本列表读取失败。"
        listed = next(
            (item for item in versions if item.get("version_key") == KB_VERSION_KEY), None
        )
        assert listed is not None, "新版本未出现在版本记录中。"
        documents = listed.get("documents") or []
        assert len(documents) == 1 and documents[0]["source_name"] == KB_DOCUMENT_NAME
        assert documents[0]["authorization_scope_ref"] == KB_AUTHORIZATION
        assert documents[0]["document_kind"] == KB_DOCUMENT_KIND
        body_text = json.dumps(versions, ensure_ascii=False)
        assert KB_DOCUMENT_TEXT not in body_text, "版本记录不应包含资料正文。"

        status, answer = client.request(
            "POST",
            "/api/v1/chat",
            {
                "question": "售后规则规定了什么内容？",
                "session_id": "kb-acceptance-session-1",
            },
        )
        assert status == 200, f"问答请求失败：{answer}"
        rag_evidence = answer.get("rag_evidence") or {}
        assert rag_evidence.get("knowledge_base_version_key") == KB_VERSION_KEY, (
            "回答未关联新发布的知识库版本。"
        )
        assert rag_evidence.get("knowledge_base_version_id") == published.get(
            "knowledge_base_version_id"
        )
        sources = answer.get("sources") or []
        assert len(sources) >= 1, "回答没有文档来源。"
        assert rag_evidence.get("retrieval_contract_version") == RETRIEVAL_CONTRACT_VERSION, (
            "回答必须记录本次发布版本的检索契约。"
        )
        assert answer.get("cache_status") == "miss", "首次独立问答应写入短时缓存。"

        status, repeated_answer = client.request(
            "POST",
            "/api/v1/chat",
            {
                "question": "售后规则规定了什么内容？",
                "session_id": "kb-acceptance-session-2",
            },
        )
        assert status == 200, f"重复问答请求失败：{repeated_answer}"
        assert repeated_answer.get("cache_status") == "hit", (
            "同一登录主体的重复独立问答应命中缓存。"
        )
        assert repeated_answer.get("session_id") == "kb-acceptance-session-2"
        assert repeated_answer.get("execution_id") is None
        assert repeated_answer.get("agent_run_id") is None

        status, _ = client.request("POST", "/api/v1/auth/logout", csrf=True)
        assert status == 204, "退出失败。"

        status, _ = client.request("GET", "/api/v1/knowledge-bases")
        assert status == 401, "退出后访问知识库列表应被拒绝。"

    print(
        json.dumps(
            {
                "success": True,
                "versionKey": KB_VERSION_KEY,
                "documentCount": 1,
                "listShowsSummaryOnly": True,
                "questionAnswer": {
                    "knowledgeBaseVersionKey": rag_evidence.get("knowledge_base_version_key"),
                    "retrievalContractVersion": rag_evidence.get("retrieval_contract_version"),
                    "sourceCount": len(sources),
                },
                "responseCache": "miss_then_hit",
                "unauthorizedBlocked": True,
                "environment": "temporary_public_synthetic",
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main_acceptance()
