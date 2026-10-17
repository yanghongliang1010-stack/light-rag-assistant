"""身份／版本隔离的有界缓存：同键合并、空值、租约、逻辑过期及可选 Redis。"""

from __future__ import annotations

import copy
import hmac
import json
import math
import os
import random
import secrets
import unicodedata
import weakref
from collections import OrderedDict
from dataclasses import dataclass, field
from hashlib import sha256
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic, sleep, time
from typing import Callable, Generic, TypeVar

from pydantic import BaseModel

from app.redis_cache import RedisCacheBackend, RedisCacheUnavailable, redis_backend_from_environment

T = TypeVar("T")
_registry: weakref.WeakSet = weakref.WeakSet()
_registry_lock = Lock()


class CacheBusyError(RuntimeError):
    """不能获得有界回源名额或等待结束；调用方可安全返回 503。"""


@dataclass(frozen=True)
class CacheResolution(Generic[T]):
    value: T
    status: str


@dataclass(frozen=True)
class _CacheEntry(Generic[T]):
    value: T
    fresh_until: float
    hard_until: float
    negative: bool
    size: int


@dataclass
class _Flight(Generic[T]):
    deadline: float
    token: str = field(default_factory=lambda: secrets.token_hex(16))
    event: Event = field(default_factory=Event)
    value: T | None = None
    has_value: bool = False
    error: BaseException | None = None


class QueryResponseCache(Generic[T]):
    """不把缓存当作事实来源；过期复用必须由调用方显式允许。"""

    def __init__(
        self,
        *,
        enabled: bool = True,
        ttl_seconds: float = 45.0,
        max_entries: int = 512,
        wait_seconds: float = 25.0,
        clock: Callable[[], float] = monotonic,
        secret: bytes | None = None,
        namespace: str = "query-response",
        backend: RedisCacheBackend | None = None,
        negative_ttl_seconds: float = 90.0,
        ttl_jitter: float = 0.1,
        stale_seconds: float = 60.0,
        lease_seconds: float = 30.0,
        max_inflight: int = 128,
        max_concurrent_loads: int = 32,
        max_refreshes: int = 4,
        max_bytes: int = 32_000_000,
        serializer: Callable[[T], str] | None = None,
        deserializer: Callable[[str], T] | None = None,
        random_value: Callable[[], float] = random.random,
        wall_clock: Callable[[], float] = time,
        copy_values: bool = True,
    ):
        if not math.isfinite(ttl_seconds) or ttl_seconds <= 0:
            raise ValueError("QUERY_RESPONSE_CACHE_TTL_INVALID")
        if not 1 <= max_entries <= 4096:
            raise ValueError("QUERY_RESPONSE_CACHE_CAPACITY_INVALID")
        if not math.isfinite(wait_seconds) or wait_seconds <= 0:
            raise ValueError("QUERY_RESPONSE_CACHE_WAIT_INVALID")
        if not 60 <= negative_ttl_seconds <= 120:
            raise ValueError("CACHE_NEGATIVE_TTL_INVALID")
        if not 0 <= ttl_jitter <= 0.5 or not 0 <= stale_seconds <= 600:
            raise ValueError("CACHE_EXPIRY_CONFIG_INVALID")
        if not math.isfinite(lease_seconds) or lease_seconds <= 0:
            raise ValueError("CACHE_LEASE_INVALID")
        if not all(
            type(value) is int and value > 0
            for value in (max_inflight, max_concurrent_loads, max_refreshes, max_bytes)
        ):
            raise ValueError("CACHE_LIMIT_INVALID")
        self.namespace = namespace
        self._enabled, self._ttl_seconds = enabled, ttl_seconds
        self._max_entries, self._wait_seconds = max_entries, wait_seconds
        self._clock, self._wall_clock = clock, wall_clock
        self._secret = secret or secrets.token_bytes(32)
        self._backend = backend
        self._remote_generation: str | None = None
        self._redis_online = False
        self._negative_ttl, self._jitter, self._stale_seconds = (
            negative_ttl_seconds,
            ttl_jitter,
            stale_seconds,
        )
        self._lease_seconds, self._max_inflight = lease_seconds, max_inflight
        self._max_bytes, self._bytes = max_bytes, 0
        self._serialize = serializer or (
            lambda value: json.dumps(
                value,
                ensure_ascii=False,
                allow_nan=False,
                default=_json_model if backend is None else None,
            )
        )
        self._deserialize = deserializer or json.loads
        self._random = random_value
        self._copy_values = copy_values
        self._entries: OrderedDict[str, _CacheEntry[T]] = OrderedDict()
        self._inflight: dict[tuple[int, str], _Flight[T]] = {}
        self._generation = 0
        self._lock = Lock()
        self._loads = BoundedSemaphore(max_concurrent_loads)
        self._refreshes = BoundedSemaphore(max_refreshes)
        self._closed = False
        self._stats = dict.fromkeys(
            (
                "hits",
                "misses",
                "bypasses",
                "coalesced",
                "expired",
                "evictions",
                "wait_timeouts",
                "negative_hits",
                "stale_hits",
                "refreshes",
                "refresh_failures",
                "lock_contentions",
                "lease_expired",
                "overloads",
                "redis_errors",
                "corrupt_entries",
            ),
            0,
        )
        with _registry_lock:
            _registry.add(self)

    @classmethod
    def from_environment(cls, *, namespace="query-response", **overrides):
        backend = (
            overrides.pop("backend")
            if "backend" in overrides
            else redis_backend_from_environment(namespace)
        )
        secret = os.getenv("QA_CORE_CACHE_HMAC_SECRET", "").encode() if backend else None
        options = dict(
            enabled=_env_bool("QA_CORE_RESPONSE_CACHE_ENABLED", default=True),
            ttl_seconds=_env_float(
                "QA_CORE_RESPONSE_CACHE_TTL_SECONDS", default=45, minimum=5, maximum=300
            ),
            max_entries=_env_int(
                "QA_CORE_RESPONSE_CACHE_MAX_ENTRIES", default=512, minimum=16, maximum=4096
            ),
            wait_seconds=_env_float(
                "QA_CORE_RESPONSE_CACHE_WAIT_SECONDS", default=25, minimum=1, maximum=45
            ),
            negative_ttl_seconds=_env_float(
                "QA_CORE_CACHE_NULL_TTL_SECONDS", default=90, minimum=60, maximum=120
            ),
            ttl_jitter=_env_float("QA_CORE_CACHE_TTL_JITTER", default=0.1, minimum=0, maximum=0.5),
            lease_seconds=_env_float(
                "QA_CORE_CACHE_LOCK_SECONDS", default=30, minimum=1, maximum=120
            ),
            max_concurrent_loads=_env_int(
                "QA_CORE_CACHE_MAX_LOADS", default=32, minimum=1, maximum=64
            ),
            max_inflight=_env_int(
                "QA_CORE_CACHE_MAX_INFLIGHT", default=128, minimum=8, maximum=512
            ),
            namespace=namespace,
            backend=backend,
            secret=secret,
        )
        options.update(overrides)
        return cls(**options)

    def _count(self, name, amount=1):
        with self._lock:
            self._stats[name] += amount

    def _copy(self, value):
        return copy.deepcopy(value) if self._copy_values else value

    def _reset_locked(self):
        self._generation += 1
        self._entries.clear()
        self._bytes = 0
        for flight in self._inflight.values():
            flight.error = CacheBusyError("CACHE_VERSION_CHANGED")
            flight.event.set()
        self._inflight.clear()

    def _sync_remote(self):
        if self._backend is None:
            return None
        try:
            remote = self._backend.generation()
        except RedisCacheUnavailable:
            with self._lock:
                self._stats["redis_errors"] += 1
                if self._redis_online:
                    self._reset_locked()
                self._redis_online = False
                self._remote_generation = None
            return None
        with self._lock:
            if self._remote_generation != remote:
                self._reset_locked()
                self._remote_generation = remote
            self._redis_online = True
        return remote

    def _read_remote(self, key, remote):
        if remote is None or self._backend is None:
            return None
        try:
            envelope = self._backend.read(remote, key)
            if envelope is None:
                return None
            if not hmac.compare_digest(
                envelope["signature"], self._sign_envelope(envelope, key, remote)
            ):
                self._count("corrupt_entries")
                return None
            value = self._deserialize(envelope["value"])
            now = self._clock()
            hard_remaining = envelope["_redis_ttl_seconds"]
            stale_window = envelope["hard_until"] - envelope["fresh_until"]
            return _CacheEntry(
                value,
                now + max(0, hard_remaining - stale_window),
                now + hard_remaining,
                envelope["negative"],
                len(envelope["value"].encode()),
            )
        except RedisCacheUnavailable:
            self._count("redis_errors")
        except (ValueError, TypeError, KeyError):
            self._count("corrupt_entries")
        return None

    def _remember_locked(self, key, entry):
        if entry.size > self._max_bytes:
            return False
        previous = self._entries.pop(key, None)
        if previous:
            self._bytes -= previous.size
        self._entries[key] = entry
        self._bytes += entry.size
        while len(self._entries) > self._max_entries or self._bytes > self._max_bytes:
            _, evicted = self._entries.popitem(last=False)
            self._bytes -= evicted.size
            self._stats["evictions"] += 1
        return True

    def _sign_envelope(self, envelope, key, remote):
        material = json.dumps(
            [
                remote,
                key,
                envelope["value"],
                envelope["fresh_until"],
                envelope["hard_until"],
                envelope["negative"],
            ],
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode()
        return hmac.new(self._secret, material, sha256).hexdigest()

    def _lookup_locked(self, key):
        entry = self._entries.get(key)
        if entry is not None:
            if entry.hard_until <= self._clock():
                self._entries.pop(key)
                self._bytes -= entry.size
                self._stats["expired"] += 1
                return None
            self._entries.move_to_end(key)
        return entry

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
        negative: Callable[[T], bool] | None = None,
        allow_stale: bool = False,
    ) -> CacheResolution[T]:
        if self._closed:
            raise CacheBusyError("CACHE_CLOSED")
        if not self._enabled or not enabled_for_request:
            self._count("bypasses")
            return CacheResolution(self._bounded_compute(compute), "bypassed")
        key = self._key(
            scope=scope, runtime_ref=runtime_ref, version_ref=version_ref, question=question
        )
        remote = self._sync_remote()
        with self._lock:
            generation = self._generation
            entry = self._lookup_locked(key)
        if entry is None:
            fetched = self._read_remote(key, remote)
            if fetched:
                with self._lock:
                    if generation == self._generation:
                        self._remember_locked(key, fetched)
                        entry = fetched
        if entry and entry.fresh_until > self._clock():
            self._count("hits")
            if entry.negative:
                self._count("negative_hits")
            return CacheResolution(
                self._copy(entry.value), "negative_hit" if entry.negative else "hit"
            )
        stale = bool(
            entry and allow_stale and not entry.negative and entry.hard_until > self._clock()
        )
        with self._lock:
            ticket = (generation, key)
            flight = self._inflight.get(ticket)
            if flight and flight.deadline <= self._clock():
                flight.error = CacheBusyError("CACHE_LEASE_EXPIRED")
                flight.event.set()
                self._inflight.pop(ticket)
                self._stats["lease_expired"] += 1
                flight = None
            leader = flight is None
            if leader and len(self._inflight) >= self._max_inflight:
                self._stats["overloads"] += 1
                if stale:
                    self._stats["stale_hits"] += 1
                    return CacheResolution(self._copy(entry.value), "stale")
                raise CacheBusyError("CACHE_INFLIGHT_LIMIT")
            if leader:
                flight = _Flight[T](self._clock() + self._lease_seconds + self._wait_seconds)
                self._inflight[ticket] = flight
        if stale:
            self._count("stale_hits")
            if leader:
                if self._refreshes.acquire(blocking=False):
                    Thread(
                        target=self._background,
                        args=(ticket, flight, remote, compute, cacheable, negative, allow_stale),
                        daemon=True,
                    ).start()
                else:
                    self._finish(ticket, flight, error=CacheBusyError("CACHE_REFRESH_LIMIT"))
            return CacheResolution(self._copy(entry.value), "stale")
        if not leader:
            if not flight.event.wait(self._wait_seconds):
                self._count("wait_timeouts")
                raise CacheBusyError("CACHE_WAIT_TIMEOUT")
            if flight.error is not None:
                raise flight.error
            if not flight.has_value:
                raise CacheBusyError("CACHE_VERSION_CHANGED")
            self._count("coalesced")
            self._count("hits")
            return CacheResolution(self._copy(flight.value), "coalesced")
        return self._lead(ticket, flight, remote, compute, cacheable, negative, allow_stale)

    def _bounded_compute(self, compute):
        if not self._loads.acquire(timeout=min(self._wait_seconds, 0.25)):
            self._count("overloads")
            raise CacheBusyError("CACHE_LOAD_LIMIT")
        try:
            return compute()
        finally:
            self._loads.release()

    def _background(self, *args):
        try:
            self._count("refreshes")
            self._lead(*args)
        except Exception:
            self._count("refresh_failures")
        finally:
            self._refreshes.release()

    def _lead(self, ticket, flight, remote, compute, cacheable, negative, allow_stale):
        generation, key = ticket
        acquired = False
        try:
            if remote is not None and self._backend is not None:
                deadline = monotonic() + self._wait_seconds
                while True:
                    try:
                        acquired = self._backend.acquire(
                            remote, key, flight.token, self._lease_seconds
                        )
                        if acquired:
                            # 锁与第一次读取之间，前一持有者可能已经写完。
                            previous = self._read_remote(key, remote)
                            if previous and previous.fresh_until > self._clock():
                                with self._lock:
                                    if generation == self._generation:
                                        self._remember_locked(key, previous)
                                self._finish(ticket, flight, value=previous.value)
                                self._count("coalesced")
                                self._count("hits")
                                return CacheResolution(self._copy(previous.value), "coalesced")
                            break
                        self._count("lock_contentions")
                        previous = self._read_remote(key, remote)
                        if previous and previous.fresh_until > self._clock():
                            with self._lock:
                                if generation == self._generation:
                                    self._remember_locked(key, previous)
                            self._finish(ticket, flight, value=previous.value)
                            self._count("coalesced")
                            self._count("hits")
                            return CacheResolution(self._copy(previous.value), "coalesced")
                    except RedisCacheUnavailable:
                        self._count("redis_errors")
                        remote = None
                        break
                    if monotonic() >= deadline:
                        self._count("wait_timeouts")
                        raise CacheBusyError("CACHE_LOCK_WAIT_TIMEOUT")
                    sleep(0.01 + self._random() * 0.02)
            flight.deadline = self._clock() + self._lease_seconds
            value = self._bounded_compute(compute)
            is_negative = bool(negative(value)) if negative else value is None
            should_cache = is_negative or bool(cacheable(value))
            if not should_cache:
                self._count("bypasses")
                self._finish(ticket, flight, value=value)
                return CacheResolution(value, "bypassed")
            try:
                encoded = self._serialize(value)
                if not isinstance(encoded, str):
                    raise ValueError("CACHE_SERIALIZER_INVALID")
            except (ValueError, TypeError, OverflowError):
                # 缓存编码失败不能让已经成功的业务请求失败。
                self._count("bypasses")
                self._finish(ticket, flight, value=value)
                return CacheResolution(value, "bypassed")
            ttl = self._negative_ttl
            if is_negative:
                ttl = min(120, max(60, ttl + (self._random() * 2 - 1) * 30))
            else:
                ttl = self._ttl_seconds * (1 + (self._random() * 2 - 1) * self._jitter)
            hard_ttl = ttl + (self._stale_seconds if allow_stale and not is_negative else 0)
            now = self._clock()
            entry = _CacheEntry(
                self._copy(value), now + ttl, now + hard_ttl, is_negative, len(encoded.encode())
            )
            with self._lock:
                owner = (
                    generation == self._generation
                    and self._inflight.get(ticket) is flight
                    and self._clock() < flight.deadline
                )
            if owner and acquired and self._backend is not None and remote is not None:
                wall = self._wall_clock()
                try:
                    envelope = dict(
                        format=1,
                        value=encoded,
                        fresh_until=wall + ttl,
                        hard_until=wall + hard_ttl,
                        negative=is_negative,
                    )
                    envelope["signature"] = self._sign_envelope(envelope, key, remote)
                    owner = self._backend.store(
                        remote,
                        key,
                        flight.token,
                        envelope,
                        hard_ttl,
                    )
                except RedisCacheUnavailable:
                    self._count("redis_errors")
                    owner = False
            with self._lock:
                owner = (
                    owner
                    and generation == self._generation
                    and self._inflight.get(ticket) is flight
                    and self._clock() < flight.deadline
                )
                saved = owner and self._remember_locked(key, entry)
                self._stats["misses" if saved else "bypasses"] += 1
            self._finish(ticket, flight, value=value)
            return CacheResolution(value, "miss" if saved else "bypassed")
        except BaseException as error:
            self._finish(ticket, flight, error=error)
            raise
        finally:
            if acquired and self._backend is not None and remote is not None:
                try:
                    self._backend.release(remote, key, flight.token)
                except RedisCacheUnavailable:
                    self._count("redis_errors")

    def _finish(self, ticket, flight, *, value=None, error=None):
        with self._lock:
            if self._inflight.get(ticket) is flight:
                self._inflight.pop(ticket)
            # 发布／租约替换已唤醒的旧等待者不能收到迟到结果。
            if not flight.event.is_set():
                flight.value, flight.has_value, flight.error = value, error is None, error
                flight.event.set()

    def clear(self):
        with self._lock:
            self._reset_locked()
        if self._backend:
            try:
                remote = self._backend.invalidate()
                with self._lock:
                    self._remote_generation = remote
                    self._redis_online = True
            except RedisCacheUnavailable:
                self._count("redis_errors")
                with self._lock:
                    self._redis_online = False
                    self._remote_generation = None
                return False
        return True

    def close(self):
        with self._lock:
            self._closed = True
            self._reset_locked()
        if self._backend:
            self._backend.close()
        with _registry_lock:
            _registry.discard(self)

    def snapshot(self):
        with self._lock:
            accesses = self._stats["hits"] + self._stats["misses"]
            return dict(
                self._stats,
                enabled=self._enabled,
                entries=len(self._entries),
                in_flight=len(self._inflight),
                bytes=self._bytes,
                backend="redis" if self._backend else "memory",
                redis_online=self._redis_online,
                redis_state=(
                    "not_configured"
                    if not self._backend
                    else "ready"
                    if self._redis_online
                    else "unavailable"
                    if self._stats["redis_errors"]
                    else "unverified"
                ),
                configuration={
                    "ttl_seconds": self._ttl_seconds,
                    "negative_ttl_seconds": self._negative_ttl,
                    "ttl_jitter": self._jitter,
                    "stale_seconds": self._stale_seconds,
                    "lease_seconds": self._lease_seconds,
                    "wait_seconds": self._wait_seconds,
                    "max_entries": self._max_entries,
                    "max_inflight": self._max_inflight,
                    "max_bytes": self._max_bytes,
                },
                hit_rate=round(self._stats["hits"] / accesses, 4) if accesses else 0,
            )

    def _key(self, *, scope, runtime_ref, version_ref, question):
        parts = (
            scope.strip(),
            runtime_ref.strip(),
            version_ref.strip(),
            _normalize_question(question),
        )
        if not all(parts):
            raise ValueError("QUERY_RESPONSE_CACHE_KEY_PART_INVALID")
        material = json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode()
        return hmac.new(self._secret, material, sha256).hexdigest()


def invalidate_cache_namespace(namespace: str):
    """提交后的失效入口；独立 Worker 也能旋转 Redis 代次。"""
    with _registry_lock:
        caches = [cache for cache in _registry if cache.namespace == namespace]
    if caches:
        successful = True
        for cache in caches:
            successful = cache.clear() and successful
        if not successful:
            raise RedisCacheUnavailable("CACHE_POST_COMMIT_INVALIDATION_FAILED")
    else:
        backend = redis_backend_from_environment(namespace)
        if backend:
            try:
                backend.invalidate()
            finally:
                backend.close()


def _json_model(value):
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    raise TypeError("CACHE_VALUE_NOT_JSON")


def _normalize_question(value):
    return " ".join(unicodedata.normalize("NFKC", value).split())


def _env_bool(name, *, default):
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    if value.strip().lower() in {"true", "1", "yes"}:
        return True
    if value.strip().lower() in {"false", "0", "no"}:
        return False
    raise ValueError(f"{name}_INVALID")


def _env_int(name, *, default, minimum, maximum):
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as error:
        raise ValueError(f"{name}_INVALID") from error
    if not minimum <= value <= maximum:
        raise ValueError(f"{name}_OUT_OF_RANGE")
    return value


def _env_float(name, *, default, minimum, maximum):
    try:
        value = float(os.getenv(name, str(default)))
    except ValueError as error:
        raise ValueError(f"{name}_INVALID") from error
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(f"{name}_OUT_OF_RANGE")
    return value
