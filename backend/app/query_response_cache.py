# =============================================================================
# QA Core 模块说明：backend/app/query_response_cache.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""短时、版本化的只读问答响应缓存。

缓存只存在于当前进程，键只保存 HMAC 摘要，不记录问题、用户标识或业务正文。
它的目标是削减同一授权范围内的重复只读计算，并用 single-flight 合并突发相同
请求；它不是业务数据的事实来源，也不能替代跨进程 Redis 缓存。
"""

from __future__ import annotations

import hmac
import os
import secrets
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
from threading import Event, Lock
from time import monotonic
from typing import Callable, Generic, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class CacheResolution(Generic[T]):
    """一次读取结果；状态可安全展示和聚合，不包含缓存键。"""

    value: T
    status: str


@dataclass(frozen=True)
class _CacheEntry(Generic[T]):
    value: T
    expires_at: float


class QueryResponseCache(Generic[T]):
    """有容量/TTL 边界的进程内 LRU 与同键请求合并器。"""

    def __init__(
        self,
        *,
        enabled: bool = True,
        ttl_seconds: float = 45.0,
        max_entries: int = 512,
        wait_seconds: float = 25.0,
        clock: Callable[[], float] = monotonic,
        secret: bytes | None = None,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("QUERY_RESPONSE_CACHE_TTL_INVALID")
        if not 1 <= max_entries <= 4096:
            raise ValueError("QUERY_RESPONSE_CACHE_CAPACITY_INVALID")
        if wait_seconds <= 0:
            raise ValueError("QUERY_RESPONSE_CACHE_WAIT_INVALID")
        self._enabled = enabled
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._wait_seconds = wait_seconds
        self._clock = clock
        self._secret = secret or secrets.token_bytes(32)
        self._entries: OrderedDict[str, _CacheEntry[T]] = OrderedDict()
        self._inflight: dict[str, Event] = {}
        self._lock = Lock()
        self._hits = 0
        self._misses = 0
        self._bypasses = 0
        self._coalesced = 0
        self._expired = 0
        self._evictions = 0
        self._wait_timeouts = 0

    @classmethod
    def from_environment(cls) -> "QueryResponseCache[T]":
        """读取严格受限的本机缓存配置；默认开启短时内存缓存。"""
        return cls(
            enabled=_env_bool("QA_CORE_RESPONSE_CACHE_ENABLED", default=True),
            ttl_seconds=_env_float(
                "QA_CORE_RESPONSE_CACHE_TTL_SECONDS", default=45.0, minimum=5.0, maximum=300.0
            ),
            max_entries=_env_int(
                "QA_CORE_RESPONSE_CACHE_MAX_ENTRIES", default=512, minimum=16, maximum=4096
            ),
            wait_seconds=_env_float(
                "QA_CORE_RESPONSE_CACHE_WAIT_SECONDS", default=25.0, minimum=1.0, maximum=45.0
            ),
        )

    def get_or_compute(
        self,
        *,
        scope: str,
        runtime_ref: str,
        version_ref: str,
        question: str,
        enabled_for_request: bool,
        compute: Callable[[], T],
        cacheable: Callable[[T], bool],
    ) -> CacheResolution[T]:
        """返回缓存、合并等待或一次安全的真实计算结果。

        ``enabled_for_request`` 由调用方根据会话依赖、风险路由和权限边界决定。
        对于未缓存的异常，永远唤醒等待者但不写入负缓存。
        """
        if not self._enabled or not enabled_for_request:
            self._record_bypass()
            return CacheResolution(value=compute(), status="bypassed")
        key = self._key(
            scope=scope, runtime_ref=runtime_ref, version_ref=version_ref, question=question
        )
        now = self._clock()
        with self._lock:
            entry = self._get_active_locked(key, now)
            if entry is not None:
                self._hits += 1
                return CacheResolution(value=entry.value, status="hit")
            in_flight = self._inflight.get(key)
            if in_flight is None:
                in_flight = Event()
                self._inflight[key] = in_flight
                leader = True
            else:
                leader = False

        if not leader:
            if in_flight.wait(self._wait_seconds):
                with self._lock:
                    entry = self._get_active_locked(key, self._clock())
                    if entry is not None:
                        self._hits += 1
                        self._coalesced += 1
                        return CacheResolution(value=entry.value, status="coalesced")
                # 领导者失败或结果不适合缓存时，当前请求自己执行；不复用错误。
                self._record_bypass()
                return CacheResolution(value=compute(), status="bypassed")
            with self._lock:
                self._wait_timeouts += 1
                self._bypasses += 1
            return CacheResolution(value=compute(), status="bypassed")

        try:
            value = compute()
        except BaseException:
            self._finish_inflight(key)
            raise
        if not cacheable(value):
            self._record_bypass()
            self._finish_inflight(key)
            return CacheResolution(value=value, status="bypassed")
        with self._lock:
            self._entries[key] = _CacheEntry(
                value=value, expires_at=self._clock() + self._ttl_seconds
            )
            self._entries.move_to_end(key)
            self._misses += 1
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)
                self._evictions += 1
            event = self._inflight.pop(key, None)
            if event is not None:
                event.set()
        return CacheResolution(value=value, status="miss")

    def clear(self) -> None:
        """主动清理当前进程的响应，不影响正在执行的请求。"""
        with self._lock:
            self._entries.clear()

    def snapshot(self) -> dict[str, int | bool | float]:
        """只返回低基数聚合，绝不返回缓存键、问题或答案。"""
        with self._lock:
            accesses = self._hits + self._misses
            return {
                "enabled": self._enabled,
                "entries": len(self._entries),
                "in_flight": len(self._inflight),
                "hits": self._hits,
                "misses": self._misses,
                "bypasses": self._bypasses,
                "coalesced": self._coalesced,
                "expired": self._expired,
                "evictions": self._evictions,
                "wait_timeouts": self._wait_timeouts,
                "hit_rate": round(self._hits / accesses, 4) if accesses else 0.0,
            }

    def _key(self, *, scope: str, runtime_ref: str, version_ref: str, question: str) -> str:
        parts = (
            scope.strip(),
            runtime_ref.strip(),
            version_ref.strip(),
            _normalize_question(question),
        )
        if not all(parts):
            raise ValueError("QUERY_RESPONSE_CACHE_KEY_PART_INVALID")
        material = "\x1f".join(parts).encode("utf-8")
        return hmac.new(self._secret, material, sha256).hexdigest()

    def _get_active_locked(self, key: str, now: float) -> _CacheEntry[T] | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        if entry.expires_at <= now:
            self._entries.pop(key, None)
            self._expired += 1
            return None
        self._entries.move_to_end(key)
        return entry

    def _finish_inflight(self, key: str) -> None:
        with self._lock:
            event = self._inflight.pop(key, None)
            if event is not None:
                event.set()

    def _record_bypass(self) -> None:
        with self._lock:
            self._bypasses += 1


def _normalize_question(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split())


def _env_bool(name: str, *, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    if value.strip().lower() in {"true", "1", "yes"}:
        return True
    if value.strip().lower() in {"false", "0", "no"}:
        return False
    raise ValueError(f"{name}_INVALID")


def _env_int(name: str, *, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as error:
        raise ValueError(f"{name}_INVALID") from error
    if not minimum <= value <= maximum:
        raise ValueError(f"{name}_OUT_OF_RANGE")
    return value


def _env_float(name: str, *, default: float, minimum: float, maximum: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except ValueError as error:
        raise ValueError(f"{name}_INVALID") from error
    if not minimum <= value <= maximum:
        raise ValueError(f"{name}_OUT_OF_RANGE")
    return value
