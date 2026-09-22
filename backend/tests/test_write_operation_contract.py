# =============================================================================
# QA Core 模块说明：backend/tests/test_write_operation_contract.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""P2.4 写操作检查点的受控回归。"""

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from app.main import app
from app.write_operation_contract import (
    WRITE_OPERATION_DISABLED,
    WriteOperationContractError,
    preview_future_write_operation,
)


class WriteOperationContractTests(unittest.TestCase):
    def test_preview_is_disabled_and_exposes_all_required_checkpoints(self) -> None:
        idempotency_key = str(uuid4())
        preview = preview_future_write_operation(
            operation_key="inventory-adjustment",
            idempotency_key=idempotency_key,
        )

        self.assertFalse(preview.execution_allowed)
        self.assertEqual(preview.reason_code, WRITE_OPERATION_DISABLED)
        self.assertNotIn(idempotency_key, preview.idempotency_ref)
        self.assertEqual(len(preview.idempotency_ref), 24)
        self.assertTrue(preview.compensation_contract_required)
        self.assertEqual(
            preview.required_checkpoints,
            (
                "connector_contract",
                "dry_run_preview",
                "human_approval",
                "second_confirmation",
                "idempotency_lock",
                "execution_checkpoint",
                "compensation_contract",
                "post_execution_audit",
            ),
        )

    def test_preview_rejects_invalid_idempotency_key(self) -> None:
        with self.assertRaisesRegex(
            WriteOperationContractError, "WRITE_OPERATION_IDEMPOTENCY_INVALID"
        ):
            preview_future_write_operation(
                operation_key="inventory-adjustment",
                idempotency_key="not-a-uuid",
            )

    def test_http_preview_requires_csrf_and_has_no_execute_route(self) -> None:
        async def request(path: str, payload: dict[str, str]) -> httpx.Response:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                return await client.post(path, json=payload)

        payload = {
            "operation_key": "inventory-adjustment",
            "idempotency_key": str(uuid4()),
        }
        denied = asyncio.run(request("/api/v1/write-operations/preview", payload))
        self.assertEqual(denied.status_code, 403)

        with patch("app.main.require_csrf", return_value=None):
            response = asyncio.run(request("/api/v1/write-operations/preview", payload))
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertFalse(body["execution_allowed"])
        self.assertEqual(body["reason_code"], WRITE_OPERATION_DISABLED)
        self.assertNotIn(payload["idempotency_key"], response.text)
        route_paths = {route.path for route in app.routes}
        self.assertNotIn("/api/v1/write-operations/execute", route_paths)

    def test_http_preview_rejects_bad_uuid_without_creating_operation(self) -> None:
        async def request() -> httpx.Response:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                return await client.post(
                    "/api/v1/write-operations/preview",
                    json={
                        "operation_key": "inventory-adjustment",
                        "idempotency_key": "invalid",
                    },
                )

        with patch("app.main.require_csrf", return_value=None):
            response = asyncio.run(request())
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("invalid", response.text)


if __name__ == "__main__":
    unittest.main()
