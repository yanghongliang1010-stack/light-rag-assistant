# =============================================================================
# QA Core 模块说明：backend/tests/test_connector_reliability.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Connector 可靠性门禁的公开合成回归。"""

from __future__ import annotations

import unittest
from time import sleep

from app.connector_contract import PUBLIC_SYNTHETIC_MOCK_CONTRACT
from app.connector_reliability import (
    ConnectorCallError,
    ConnectorCallGuard,
    ConnectorCallPolicy,
    InMemoryConnectorFaultInjector,
)
from app.tool_registry import (
    ProductToolInput,
    ToolAccessContext,
    ToolDefinition,
    ToolRegistry,
    ToolResult,
)


class ConnectorReliabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock_now = 100.0
        self.injector = InMemoryConnectorFaultInjector()
        self.guard = ConnectorCallGuard[ToolResult](
            policy=ConnectorCallPolicy(
                max_attempts=2,
                timeout_seconds=0.2,
                rate_limit_calls=10,
                rate_limit_window_seconds=10.0,
                circuit_failure_threshold=2,
                circuit_cooldown_seconds=5.0,
            ),
            clock=lambda: self.clock_now,
            fault_injector=self.injector,
        )
        self.registry = ToolRegistry(connector_call_guard=self.guard)
        self.calls = 0
        self.registry.register(
            ToolDefinition(
                name="get_product",
                description="公开合成 Connector 可靠性测试。",
                input_model=ProductToolInput,
                handler=self._successful_handler,
                connector_contract=PUBLIC_SYNTHETIC_MOCK_CONTRACT,
            )
        )
        self.owner = ToolAccessContext(actor_role="owner")

    def _successful_handler(self, _input: ProductToolInput) -> ToolResult:
        self.calls += 1
        return ToolResult(
            success=True,
            tool_name="get_product",
            data={
                "product_id": "P1001",
                "name": "公开合成商品",
                "price": 1.0,
                "stock": 1,
                "status": "在售",
            },
        )

    def test_timeout_fault_retries_once_then_recovers(self) -> None:
        self.injector.inject("public-synthetic-mock", "get_product", "timeout")

        result = self.registry.execute("get_product", {"product_id": "P1001"}, context=self.owner)

        self.assertTrue(result.success)
        self.assertEqual(self.calls, 1)
        self.assertEqual(self.registry.connector_health()[0]["state"], "closed")

    def test_rate_limit_is_enforced_before_handler_execution(self) -> None:
        guard = ConnectorCallGuard[ToolResult](
            policy=ConnectorCallPolicy(
                max_attempts=1,
                timeout_seconds=0.2,
                rate_limit_calls=2,
                rate_limit_window_seconds=10.0,
                circuit_failure_threshold=2,
                circuit_cooldown_seconds=5.0,
            ),
            clock=lambda: self.clock_now,
        )
        registry = ToolRegistry(connector_call_guard=guard)
        registry.register(
            ToolDefinition(
                name="get_product",
                description="公开合成 Connector 限流测试。",
                input_model=ProductToolInput,
                handler=self._successful_handler,
                connector_contract=PUBLIC_SYNTHETIC_MOCK_CONTRACT,
            )
        )
        for _ in range(2):
            self.assertTrue(
                registry.execute("get_product", {"product_id": "P1001"}, context=self.owner).success
            )

        blocked = registry.execute("get_product", {"product_id": "P1001"}, context=self.owner)

        self.assertEqual(blocked.error_code, "CONNECTOR_RATE_LIMITED")
        self.assertEqual(self.calls, 2)

    def test_circuit_opens_after_final_failures_then_half_open_recovery_closes_it(self) -> None:
        self.injector.inject(
            "public-synthetic-mock",
            "get_product",
            "unavailable",
            "unavailable",
            "unavailable",
            "unavailable",
        )
        first = self.registry.execute("get_product", {"product_id": "P1001"}, context=self.owner)
        second = self.registry.execute("get_product", {"product_id": "P1001"}, context=self.owner)
        blocked = self.registry.execute("get_product", {"product_id": "P1001"}, context=self.owner)

        self.assertEqual(first.error_code, "CONNECTOR_EXECUTION_UNAVAILABLE")
        self.assertEqual(second.error_code, "CONNECTOR_EXECUTION_UNAVAILABLE")
        self.assertEqual(blocked.error_code, "CONNECTOR_CIRCUIT_OPEN")
        self.assertEqual(self.registry.connector_health()[0]["state"], "open")

        self.clock_now += 10.0
        recovered = self.registry.execute(
            "get_product", {"product_id": "P1001"}, context=self.owner
        )

        self.assertTrue(recovered.success)
        self.assertEqual(self.registry.connector_health()[0]["state"], "closed")

    def test_fault_injector_rejects_unknown_fault_types(self) -> None:
        with self.assertRaisesRegex(ValueError, "CONNECTOR_FAULT_INJECTION_INVALID"):
            self.injector.inject("public-synthetic-mock", "get_product", "arbitrary")

    def test_call_guard_rejects_invalid_policy_bounds(self) -> None:
        with self.assertRaisesRegex(ValueError, "CONNECTOR_RETRY_POLICY_INVALID"):
            ConnectorCallPolicy(max_attempts=4)
        with self.assertRaisesRegex(ValueError, "CONNECTOR_TIMEOUT_POLICY_INVALID"):
            ConnectorCallPolicy(timeout_seconds=0)
        with self.assertRaisesRegex(ValueError, "CONNECTOR_RATE_LIMIT_POLICY_INVALID"):
            ConnectorCallPolicy(rate_limit_calls=0)
        with self.assertRaisesRegex(ValueError, "CONNECTOR_CIRCUIT_POLICY_INVALID"):
            ConnectorCallPolicy(circuit_failure_threshold=0)

    def test_guard_returns_stable_error_for_direct_timeout_fault(self) -> None:
        self.injector.inject("public-synthetic-mock", "get_product", "timeout", "timeout")

        with self.assertRaisesRegex(ConnectorCallError, "CONNECTOR_TIMEOUT"):
            self.guard.call(
                contract=PUBLIC_SYNTHETIC_MOCK_CONTRACT,
                capability="get_product",
                handler=lambda: self._successful_handler(ProductToolInput(product_id="P1001")),
                is_transient_failure=lambda _result: False,
            )

    def test_explicit_handler_timeout_is_available_for_future_network_connectors(self) -> None:
        guard = ConnectorCallGuard[ToolResult](
            policy=ConnectorCallPolicy(
                max_attempts=1,
                timeout_seconds=0.01,
                enforce_handler_timeout=True,
            )
        )

        with self.assertRaisesRegex(ConnectorCallError, "CONNECTOR_TIMEOUT"):
            guard.call(
                contract=PUBLIC_SYNTHETIC_MOCK_CONTRACT,
                capability="get_product",
                handler=lambda: _slow_successful_product(),
                is_transient_failure=lambda _result: False,
            )


def _slow_successful_product() -> ToolResult:
    sleep(0.1)
    return ToolResult(
        success=True,
        tool_name="get_product",
        data={
            "product_id": "P1001",
            "name": "公开合成商品",
            "price": 1.0,
            "stock": 1,
            "status": "在售",
        },
    )


if __name__ == "__main__":
    unittest.main()
