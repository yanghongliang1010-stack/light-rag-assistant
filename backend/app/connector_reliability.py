# =============================================================================
# QA Core 模块说明：backend/app/connector_reliability.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""只读 Connector 的本地可靠性门禁，不持有地址、凭据或业务正文。"""

from __future__ import annotations

from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Callable, Generic, TypeVar

from app.connector_contract import ConnectorContract

T = TypeVar("T")


class ConnectorCallError(RuntimeError):
    """Connector 门禁拒绝本轮调用时返回的稳定、无正文原因码。"""


@dataclass(frozen=True)
class ConnectorCallPolicy:
    """针对公开只读 Connector 的有界重试、速率和熔断参数。"""

    max_attempts: int = 2
    timeout_seconds: float = 2.0
    enforce_handler_timeout: bool = False
    rate_limit_calls: int = 240
    rate_limit_window_seconds: float = 1.0
    circuit_failure_threshold: int = 3
    circuit_cooldown_seconds: float = 5.0

    def __post_init__(self) -> None:
        if self.max_attempts < 1 or self.max_attempts > 3:
            raise ValueError("CONNECTOR_RETRY_POLICY_INVALID")
        if self.timeout_seconds <= 0 or self.timeout_seconds > 10:
            raise ValueError("CONNECTOR_TIMEOUT_POLICY_INVALID")
        if not isinstance(self.enforce_handler_timeout, bool):
            raise ValueError("CONNECTOR_TIMEOUT_POLICY_INVALID")
        if self.rate_limit_calls < 1 or self.rate_limit_window_seconds <= 0:
            raise ValueError("CONNECTOR_RATE_LIMIT_POLICY_INVALID")
        if self.circuit_failure_threshold < 1 or self.circuit_cooldown_seconds <= 0:
            raise ValueError("CONNECTOR_CIRCUIT_POLICY_INVALID")


class InMemoryConnectorFaultInjector:
    """仅供公开合成测试的故障注入器；不从环境或用户请求读取故障指令。"""

    _ALLOWED_FAULTS = frozenset({"timeout", "unavailable"})

    def __init__(self) -> None:
        self._faults: dict[tuple[str, str], deque[str]] = defaultdict(deque)
        self._lock = Lock()

    def inject(self, connector_key: str, capability: str, *faults: str) -> None:
        if (
            not connector_key
            or not capability
            or any(fault not in self._ALLOWED_FAULTS for fault in faults)
        ):
            raise ValueError("CONNECTOR_FAULT_INJECTION_INVALID")
        with self._lock:
            self._faults[(connector_key, capability)].extend(faults)

    def next_fault(self, connector_key: str, capability: str) -> str | None:
        with self._lock:
            faults = self._faults[(connector_key, capability)]
            return faults.popleft() if faults else None


@dataclass
class _CircuitState:
    consecutive_failures: int = 0
    open_until: float = 0.0
    half_open_probe_in_flight: bool = False


class ConnectorCallGuard(Generic[T]):
    """在 Tool Gateway 内统一处理 Connector 的调用风险。"""

    def __init__(
        self,
        *,
        policy: ConnectorCallPolicy | None = None,
        clock: Callable[[], float] = monotonic,
        fault_injector: InMemoryConnectorFaultInjector | None = None,
    ) -> None:
        self._policy = policy or ConnectorCallPolicy()
        self._clock = clock
        self._fault_injector = fault_injector
        self._lock = Lock()
        self._recent_calls: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._circuits: dict[tuple[str, str], _CircuitState] = defaultdict(_CircuitState)

    def call(
        self,
        *,
        contract: ConnectorContract,
        capability: str,
        handler: Callable[[], T],
        is_transient_failure: Callable[[T], bool],
    ) -> T:
        """执行只读调用；仅暂态失败重试，熔断只基于最终失败计数。"""
        contract.validate_capability(capability)
        key = (contract.connector_key, capability)
        self._admit(key)

        final_error: ConnectorCallError | None = None
        for attempt in range(self._policy.max_attempts):
            try:
                result = self._call_once(contract, capability, handler)
            except ConnectorCallError as error:
                final_error = error
            else:
                if not is_transient_failure(result):
                    self._record_success(key)
                    return result
                final_error = None
                if attempt + 1 == self._policy.max_attempts:
                    self._record_failure(key)
                    return result

            if attempt + 1 == self._policy.max_attempts:
                self._record_failure(key)
                assert final_error is not None
                raise final_error

        raise RuntimeError("CONNECTOR_CALL_GUARD_UNREACHABLE")

    def snapshot(self) -> list[dict[str, object]]:
        """返回仅含运行治理元数据的 Connector 健康摘要。"""
        now = self._clock()
        with self._lock:
            output = []
            for (connector_key, capability), state in sorted(self._circuits.items()):
                if now < state.open_until:
                    lifecycle_state = "open"
                elif state.open_until > 0:
                    lifecycle_state = "half_open"
                else:
                    lifecycle_state = "closed"
                output.append(
                    {
                        "connector_key": connector_key,
                        "capability": capability,
                        "state": lifecycle_state,
                        "consecutive_failures": state.consecutive_failures,
                    }
                )
            return output

    def _admit(self, key: tuple[str, str]) -> None:
        now = self._clock()
        with self._lock:
            recent = self._recent_calls[key]
            window_start = now - self._policy.rate_limit_window_seconds
            while recent and recent[0] <= window_start:
                recent.popleft()
            if len(recent) >= self._policy.rate_limit_calls:
                raise ConnectorCallError("CONNECTOR_RATE_LIMITED")
            state = self._circuits[key]
            if now < state.open_until:
                raise ConnectorCallError("CONNECTOR_CIRCUIT_OPEN")
            if state.open_until > 0:
                if state.half_open_probe_in_flight:
                    raise ConnectorCallError("CONNECTOR_CIRCUIT_OPEN")
                state.half_open_probe_in_flight = True
            recent.append(now)

    def _call_once(
        self,
        contract: ConnectorContract,
        capability: str,
        handler: Callable[[], T],
    ) -> T:
        fault = (
            self._fault_injector.next_fault(contract.connector_key, capability)
            if self._fault_injector is not None
            else None
        )
        if fault == "timeout":
            raise ConnectorCallError("CONNECTOR_TIMEOUT")
        if fault == "unavailable":
            raise ConnectorCallError("CONNECTOR_EXECUTION_UNAVAILABLE")

        # 公开合成 Mock 可直接读取线程亲和的临时 SQLite；不能为统一的“超时”
        # 把它搬到另一线程而改变数据库语义。未来网络 Connector 必须显式开启
        # handler 超时，或在自身传输层设置等价的有界超时合同。
        if not self._policy.enforce_handler_timeout:
            try:
                return handler()
            except ConnectorCallError:
                raise
            except Exception as error:
                raise ConnectorCallError("CONNECTOR_EXECUTION_UNAVAILABLE") from error

        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="qa-core-connector")
        future = executor.submit(handler)
        try:
            return future.result(timeout=self._policy.timeout_seconds)
        except FutureTimeoutError as error:
            future.cancel()
            raise ConnectorCallError("CONNECTOR_TIMEOUT") from error
        except ConnectorCallError:
            raise
        except Exception as error:
            raise ConnectorCallError("CONNECTOR_EXECUTION_UNAVAILABLE") from error
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def _record_success(self, key: tuple[str, str]) -> None:
        with self._lock:
            state = self._circuits[key]
            state.consecutive_failures = 0
            state.open_until = 0.0
            state.half_open_probe_in_flight = False

    def _record_failure(self, key: tuple[str, str]) -> None:
        now = self._clock()
        with self._lock:
            state = self._circuits[key]
            state.consecutive_failures += 1
            state.half_open_probe_in_flight = False
            if state.consecutive_failures >= self._policy.circuit_failure_threshold:
                state.open_until = now + self._policy.circuit_cooldown_seconds
