"""本机 Redis 缓存传输：有限连接、随机代次、租约与持有者写回校验。"""

from __future__ import annotations

import json
import math
import os
import secrets
from hashlib import sha256
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

RELEASE_LOCK = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
"""
READ_VALUE = """
local value = redis.call('GET', KEYS[1])
if not value then return {} end
return {value, redis.call('PTTL', KEYS[1])}
"""
STORE_VALUE = """
if redis.call('GET', KEYS[1]) == ARGV[1] and
   redis.call('GET', KEYS[2]) == ARGV[2] then
  redis.call('SET', KEYS[3], ARGV[3], 'PX', ARGV[4])
  return 1
end
return 0
"""


class RedisCacheUnavailable(RuntimeError):
    """只返回稳定类别，不泄漏连接串或 Redis 原始错误。"""


class RedisCacheBackend:
    def __init__(
        self,
        client: redis.Redis,
        *,
        namespace: str,
        max_value_bytes: int = 2_000_000,
        recovery_seconds: float = 1.0,
        clock=monotonic,
    ):
        digest = sha256(namespace.encode()).hexdigest()[:24]
        self.prefix = "qa-core:cache:v1:{" + digest + "}"
        self.client = client
        self.max_value_bytes = max_value_bytes
        self.recovery_seconds = recovery_seconds
        self.clock = clock
        self._lock = Lock()
        self._recovery_lock = Lock()
        self._retry_at = 0.0
        self._dirty = False
        self._closed = False
        self.failures = 0

    @property
    def generation_key(self):
        return self.prefix + ":generation"

    def _call(self, operation):
        with self._lock:
            if self._closed:
                raise RedisCacheUnavailable("CACHE_REDIS_CLOSED")
            if self.clock() < self._retry_at:
                raise RedisCacheUnavailable("CACHE_REDIS_CIRCUIT_OPEN")
        try:
            return operation()
        except (redis.RedisError, OSError, TimeoutError) as error:
            with self._lock:
                self.failures += 1
                self._retry_at = self.clock() + self.recovery_seconds
                self._dirty = True
            raise RedisCacheUnavailable("CACHE_REDIS_UNAVAILABLE") from error

    def generation(self) -> str:
        # 重连时先旋转代次；失联期间的旧结果不得重新成为共享缓存。
        with self._recovery_lock:
            with self._lock:
                dirty = self._dirty
            if dirty:
                self.invalidate()
        value = self._call(lambda: self.client.get(self.generation_key))
        if value is None:
            token = secrets.token_hex(16)
            self._call(lambda: self.client.set(self.generation_key, token, nx=True))
            value = self._call(lambda: self.client.get(self.generation_key))
        try:
            decoded = value.decode("ascii") if isinstance(value, bytes) else value
            if not isinstance(decoded, str) or len(decoded) != 32:
                raise ValueError
            int(decoded, 16)
        except (ValueError, UnicodeError, TypeError):
            # 损坏的代次只作失效处理，不能作为键的一部分。
            return self.invalidate()
        return decoded

    def invalidate(self) -> str:
        token = secrets.token_hex(16)
        self._call(lambda: self.client.set(self.generation_key, token))
        with self._lock:
            self._dirty = False
        return token

    def _key(self, generation, digest, kind):
        return f"{self.prefix}:{generation}:{kind}:{digest}"

    def acquire(self, generation, digest, token, lease_seconds) -> bool:
        return bool(
            self._call(
                lambda: self.client.set(
                    self._key(generation, digest, "lock"),
                    token,
                    nx=True,
                    px=max(1, math.ceil(lease_seconds * 1000)),
                )
            )
        )

    def release(self, generation, digest, token) -> bool:
        return bool(
            self._call(
                lambda: self.client.eval(
                    RELEASE_LOCK, 1, self._key(generation, digest, "lock"), token
                )
            )
        )

    def read(self, generation, digest):
        result = self._call(
            lambda: self.client.eval(READ_VALUE, 1, self._key(generation, digest, "value"))
        )
        if not isinstance(result, (tuple, list)) or len(result) != 2:
            return None
        payload, ttl_ms = result
        if type(ttl_ms) is not int or ttl_ms <= 0:
            return None
        if not isinstance(payload, (bytes, str)) or len(payload) > self.max_value_bytes:
            return None
        try:
            envelope = json.loads(payload)
            fresh, hard = envelope["fresh_until"], envelope["hard_until"]
            if (
                envelope["format"] != 1
                or type(envelope["negative"]) is not bool
                or not isinstance(envelope["value"], str)
                or not all(
                    type(value) in (float, int) and math.isfinite(value) for value in (fresh, hard)
                )
                or hard < fresh
            ):
                return None
            envelope["_redis_ttl_seconds"] = ttl_ms / 1000
            return envelope
        except (ValueError, KeyError, TypeError):
            return None

    def store(self, generation, digest, token, envelope, ttl_seconds) -> bool:
        payload = json.dumps(envelope, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        if len(payload.encode()) > self.max_value_bytes:
            return False
        return bool(
            self._call(
                lambda: self.client.eval(
                    STORE_VALUE,
                    3,
                    self.generation_key,
                    self._key(generation, digest, "lock"),
                    self._key(generation, digest, "value"),
                    generation,
                    token,
                    payload,
                    max(1, math.ceil(ttl_seconds * 1000)),
                )
            )
        )

    def close(self):
        with self._lock:
            self._closed = True
        self.client.close()
        self.client.connection_pool.disconnect()


def cache_redis_client(url: str):
    """缓存专用连接池：连接和连接池等待都有上限，无隐式重试。"""
    pool = redis.BlockingConnectionPool.from_url(
        url,
        timeout=0.3,
        socket_connect_timeout=0.3,
        socket_timeout=0.3,
        retry_on_timeout=False,
        retry=Retry(NoBackoff(), 0),
        max_connections=64,
        decode_responses=False,
    )
    return redis.Redis(connection_pool=pool)


def redis_backend_from_environment(namespace: str) -> RedisCacheBackend | None:
    url = os.getenv("QA_CORE_RESPONSE_CACHE_REDIS_URL", "").strip()
    if not url:
        return None
    parsed = urlsplit(url)
    if parsed.scheme not in {"redis", "rediss", "unix"}:
        raise ValueError("CACHE_REDIS_URL_INVALID")
    if parsed.scheme == "unix":
        if not parsed.path.startswith("/") or not parsed.path:
            raise ValueError("CACHE_REDIS_URL_INVALID")
    elif (parsed.hostname or "").lower() not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("CACHE_REDIS_LOCAL_ONLY")
    secret = os.getenv("QA_CORE_CACHE_HMAC_SECRET", "")
    if len(secret.encode()) < 32:
        raise ValueError("CACHE_SHARED_HMAC_SECRET_REQUIRED")
    client = cache_redis_client(url)
    return RedisCacheBackend(client, namespace=namespace)
