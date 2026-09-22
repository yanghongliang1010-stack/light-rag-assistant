# =============================================================================
# QA Core 模块说明：backend/tests/test_multi_agent_publish_api.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""工作流发布治理 API 的公开合成回归。"""

from __future__ import annotations

import unittest
from unittest.mock import patch

import httpx
from app.agent_lifecycle import AgentLifecycleService
from app.main import app
from app.multi_agent_store import MultiAgentDefinitionStore
from app.release_gates import ReleaseGateEvaluator
from app.release_governance import ReleaseGovernanceStore
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool


def _get(path: str) -> httpx.Response:
    import asyncio

    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.post(path)

    return asyncio.run(send())


def _post_json(path: str, payload: dict[str, int]) -> httpx.Response:
    import asyncio

    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.post(path, json=payload)

    return asyncio.run(send())


class WorkflowPublishApiTests(unittest.TestCase):
    def test_legacy_direct_publish_is_always_rejected(self) -> None:
        with patch("app.main.require_csrf", return_value=None):
            response = _get("/api/v1/workflows/structured-evidence/publish")

        self.assertEqual(response.status_code, 409)
        self.assertIn("request_id", response.text)

    def test_publish_requires_csrf(self) -> None:
        with patch("app.main.multi_agent_definition_store", object()):
            response = _get("/api/v1/workflows/structured-evidence/publish")

        self.assertEqual(response.status_code, 403)
        self.assertIn("CSRF", response.text)

    def test_governed_release_runs_gates_then_promotes_and_auto_rolls_back(self) -> None:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        try:
            import app.main as main_module
            from app.auth_bootstrap import metadata

            metadata.create_all(engine)
            store = MultiAgentDefinitionStore(engine)
            store.ensure_seeded()
            store.publish_workflow(workflow_key="structured-evidence")
            store.create_metadata_draft(
                workflow_key="structured-evidence",
                source_version="v1",
                version="v2",
                display_name="结构化证据流 v2",
                description="公开合成发布治理回归草稿。",
            )
            plane = store.control_plane()
            governance = ReleaseGovernanceStore(engine)
            evaluator = ReleaseGateEvaluator(
                control_plane=plane,
                tool_registry=main_module.pi_tool_registry,
            )
            with (
                patch("app.main.multi_agent_definition_store", store),
                patch("app.main.multi_agent_control_plane", plane),
                patch("app.main.release_governance_store", governance),
                patch("app.main.release_gate_evaluator", evaluator),
                patch("app.main.require_csrf", return_value=None),
            ):
                baseline = _post_json(
                    "/api/v1/workflows/structured-evidence/release-baseline",
                    {"workflow_version": "v1", "expected_workflow_row_version": 2},
                )
                self.assertEqual(baseline.status_code, 201, baseline.text)
                candidate_response = _post_json(
                    "/api/v1/workflows/structured-evidence/release-candidates",
                    {"workflow_version": "v2", "expected_workflow_row_version": 1},
                )
                self.assertEqual(candidate_response.status_code, 201, candidate_response.text)
                candidate = candidate_response.json()
                release_id = candidate["release_id"]

                evaluated = _post_json(
                    f"/api/v1/releases/{release_id}/evaluate",
                    {"expected_row_version": candidate["row_version"]},
                )
                self.assertEqual(evaluated.status_code, 200, evaluated.text)
                candidate = evaluated.json()
                self.assertEqual(candidate["state"], "regression_checked")

                for suffix in ("approval-request", "approve"):
                    action = _post_json(
                        f"/api/v1/releases/{release_id}/{suffix}",
                        {"expected_row_version": candidate["row_version"]},
                    )
                    self.assertEqual(action.status_code, 200, action.text)
                    candidate = action.json()
                self.assertEqual(candidate["state"], "approved")

                for percent in (10, 25, 50, 100):
                    rollout = _post_json(
                        f"/api/v1/releases/{release_id}/rollout",
                        {"expected_row_version": candidate["row_version"], "percent": percent},
                    )
                    self.assertEqual(rollout.status_code, 200, rollout.text)
                    candidate = rollout.json()
                self.assertEqual(candidate["state"], "canary")

                promoted = _post_json(
                    f"/api/v1/releases/{release_id}/promote",
                    {"expected_row_version": candidate["row_version"]},
                )
                self.assertEqual(promoted.status_code, 200, promoted.text)
                candidate = promoted.json()
                self.assertEqual(candidate["state"], "active")

                for _ in range(3):
                    unhealthy = _post_json(
                        f"/api/v1/releases/{release_id}/health",
                        {"healthy": False, "reason_code": "TOOL_POLICY_DENIED"},
                    )
                    self.assertEqual(unhealthy.status_code, 200, unhealthy.text)
                    candidate = unhealthy.json()
                self.assertEqual(candidate["state"], "rolled_back")
                versions = {
                    item.version: item.state
                    for item in store.list_workflow_versions(workflow_key="structured-evidence")
                }
                self.assertEqual(versions["v1"].value, "registered")
                self.assertEqual(versions["v2"].value, "superseded")
        finally:
            engine.dispose()

    def test_agent_draft_api_cannot_submit_skill_or_permission_changes(self) -> None:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        try:
            import app.main as main_module
            from app.auth_bootstrap import metadata

            metadata.create_all(engine)
            store = MultiAgentDefinitionStore(engine)
            store.ensure_seeded()
            plane = store.control_plane()
            governance = ReleaseGovernanceStore(engine)
            evaluator = ReleaseGateEvaluator(
                control_plane=plane,
                tool_registry=main_module.pi_tool_registry,
            )
            lifecycle = AgentLifecycleService(
                definition_store=store,
                release_store=governance,
                reviewed_contract_ref_provider=lambda: evaluator.reviewed_contract_ref(),
            )
            with (
                patch("app.main.multi_agent_definition_store", store),
                patch("app.main.multi_agent_control_plane", plane),
                patch("app.main.release_governance_store", governance),
                patch("app.main.release_gate_evaluator", evaluator),
                patch("app.main.agent_lifecycle_service", lifecycle),
                patch("app.main.require_csrf", return_value=None),
            ):
                created = _post_json(
                    "/api/v1/agents/product-evidence/drafts",
                    {
                        "source_version": "v1",
                        "version": "v2",
                        "display_name": "商品证据 Agent（API 草稿）",
                        "description": "API 只允许修订展示说明。",
                        "tool_names": ["query_metric"],
                        "can_write": True,
                    },
                )
                self.assertEqual(created.status_code, 201, created.text)
                draft = created.json()
                self.assertEqual(draft["state"], "draft")
                self.assertEqual(
                    draft["tool_names"],
                    [
                        "get_product",
                        "list_inventory",
                        "get_product_performance",
                        "get_order_snapshot",
                    ],
                )
                self.assertFalse(draft["can_write"])

                baseline = _post_json(
                    "/api/v1/agents/product-evidence/release-baseline",
                    {"agent_version": "v1", "expected_agent_row_version": 1},
                )
                self.assertEqual(baseline.status_code, 201, baseline.text)
                candidate = _post_json(
                    "/api/v1/agents/product-evidence/release-candidates",
                    {
                        "agent_version": "v2",
                        "expected_agent_row_version": draft["row_version"],
                        "effective_from": "2030-01-01T00:00:00Z",
                    },
                )
                self.assertEqual(candidate.status_code, 201, candidate.text)
                self.assertEqual(candidate.json()["workflow_key"], "agent:product-evidence")
                self.assertEqual(candidate.json()["effective_from"], "2030-01-01T00:00:00Z")
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
