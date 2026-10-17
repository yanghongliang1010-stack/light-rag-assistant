"""真实隔离 Redis 的 Lua、TTL、签名和跨实例并发；仅专项 runner 启用。"""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event, Lock
from unittest.mock import Mock, patch
from uuid import uuid4

import redis
from app.auth_bootstrap import metadata
from app.knowledge_store import (
    DatabaseAuthorizedRagService,
    KnowledgeBasePublisher,
    KnowledgeDocumentInput,
    _load_knowledge_base,
)
from app.query_response_cache import CacheBusyError, QueryResponseCache
from app.redis_cache import RedisCacheBackend, cache_redis_client
from sqlalchemy import create_engine
from tests.test_cache_reliability import eventually, request

PUBLIC_SECRET = b"public-synthetic-cache-test-secret-only-2026"
TEST_URL = os.getenv("QA_CORE_CACHE_TEST_REDIS_URL", "")


@unittest.skipUnless(
    TEST_URL.startswith("unix:///private/tmp/qcr-") and os.getenv("QA_CORE_TESTING") == "true",
    "requires isolated Redis cache runner",
)
class RedisCacheIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.namespace = "public-integration-" + uuid4().hex
        self.client = redis.Redis.from_url(TEST_URL, socket_timeout=0.5, socket_connect_timeout=0.5)
        self.addCleanup(self.client.close)
        self.backend = self.make_backend()

    def make_backend(self):
        client = cache_redis_client(TEST_URL)
        backend = RedisCacheBackend(client, namespace=self.namespace)
        self.addCleanup(backend.close)
        return backend

    def make_cache(self, **options):
        cache = QueryResponseCache(
            namespace=self.namespace,
            backend=self.make_backend(),
            secret=PUBLIC_SECRET,
            wait_seconds=2,
            **options,
        )
        self.addCleanup(cache.close)
        return cache

    def test_atomic_lock_sets_a_finite_ttl(self):
        generation = self.backend.generation()
        self.assertTrue(self.backend.acquire(generation, "digest", "owner", 0.3))
        ttl = self.client.pttl(self.backend._key(generation, "digest", "lock"))
        self.assertGreater(ttl, 0)
        self.assertLessEqual(ttl, 300)
        self.assertFalse(self.backend.acquire(generation, "digest", "other", 1))

    def test_crashed_owner_lock_expires_without_manual_release(self):
        generation = self.backend.generation()
        self.backend.acquire(generation, "digest", "crashed", 0.06)
        self.assertTrue(
            eventually(lambda: self.backend.acquire(generation, "digest", "successor", 1))
        )

    def test_non_owner_cannot_release_lock(self):
        generation = self.backend.generation()
        self.backend.acquire(generation, "digest", "owner", 1)
        self.assertFalse(self.backend.release(generation, "digest", "intruder"))
        self.assertTrue(self.backend.release(generation, "digest", "owner"))

    def test_expired_owner_cannot_release_successor_lock(self):
        generation = self.backend.generation()
        self.backend.acquire(generation, "digest", "old", 0.05)
        self.assertTrue(eventually(lambda: self.backend.acquire(generation, "digest", "new", 1)))
        self.assertFalse(self.backend.release(generation, "digest", "old"))
        self.assertFalse(self.backend.acquire(generation, "digest", "third", 1))

    def test_expired_owner_cannot_write_a_value(self):
        generation = self.backend.generation()
        self.backend.acquire(generation, "digest", "old", 0.05)
        self.assertTrue(eventually(lambda: self.backend.acquire(generation, "digest", "new", 1)))
        self.assertFalse(self.backend.store(generation, "digest", "old", {"value": "obsolete"}, 1))
        self.assertTrue(self.backend.store(generation, "digest", "new", {"value": "current"}, 1))

    def test_generation_change_prevents_old_writeback(self):
        generation = self.backend.generation()
        self.backend.acquire(generation, "digest", "owner", 1)
        self.backend.invalidate()
        self.assertFalse(self.backend.store(generation, "digest", "owner", {"value": "old"}, 1))

    def test_evicted_generation_never_reuses_an_old_generation(self):
        old = self.backend.generation()
        self.client.delete(self.backend.generation_key)
        current = self.backend.generation()
        self.assertNotEqual(old, current)
        self.assertEqual(len(current), 32)

    def test_corrupted_generation_is_safely_rotated(self):
        self.client.set(self.backend.generation_key, b"\xff")
        current = self.backend.generation()
        self.assertEqual(self.client.get(self.backend.generation_key).decode(), current)

    def test_cross_instance_cold_requests_have_one_source_load(self):
        caches = [self.make_cache() for _ in range(4)]
        barrier, mutex = Barrier(48), Lock()
        calls = [0]

        def compute():
            with mutex:
                calls[0] += 1
            time.sleep(0.04)
            return {"answer": "public-value"}

        def worker(index):
            barrier.wait(3)
            return request(caches[index % 4], compute).value

        with ThreadPoolExecutor(max_workers=48) as pool:
            values = list(pool.map(worker, range(48)))
        self.assertEqual(calls[0], 1)
        self.assertTrue(all(value == {"answer": "public-value"} for value in values))

    def test_acquiring_after_another_fill_double_checks_cache(self):
        cache = self.make_cache()
        first = self.make_cache()
        original = cache._backend.acquire

        def acquire(*arguments):
            request(first, lambda: "already-filled")
            return original(*arguments)

        cache._backend.acquire = acquire
        compute = Mock(return_value="duplicate")
        self.assertEqual(request(cache, compute).value, "already-filled")
        compute.assert_not_called()

    def test_negative_value_is_shared_and_has_sixty_to_one_twenty_second_ttl(self):
        cache = self.make_cache()
        request(cache, lambda: None)
        other = self.make_cache()
        compute = Mock(return_value="duplicate")
        self.assertEqual(request(other, compute).status, "negative_hit")
        compute.assert_not_called()
        key = next(iter(cache._entries))
        ttl = self.client.pttl(cache._backend._key(cache._remote_generation, key, "value"))
        self.assertGreaterEqual(ttl, 59_000)
        self.assertLessEqual(ttl, 120_000)

    def test_positive_ttls_are_distributed_instead_of_synchronized(self):
        cache = self.make_cache(ttl_seconds=100, ttl_jitter=0.2)
        for index in range(40):
            request(cache, lambda: "value", question=f"key-{index}")
        ttls = [
            self.client.pttl(cache._backend._key(cache._remote_generation, key, "value"))
            for key in cache._entries
        ]
        self.assertGreater(max(ttls) - min(ttls), 10_000)
        self.assertTrue(all(79_000 <= ttl <= 120_000 for ttl in ttls))

    def test_reader_clock_ahead_does_not_discard_unexpired_server_value(self):
        first = self.make_cache(wall_clock=lambda: 1000.0)
        request(first, lambda: "valid")
        other = self.make_cache(wall_clock=lambda: 10_000.0)
        compute = Mock(return_value="duplicate")
        self.assertEqual(request(other, compute).value, "valid")
        compute.assert_not_called()

    def test_reader_clock_behind_cannot_extend_negative_cache_past_server_ttl(self):
        first = self.make_cache(wall_clock=lambda: 10_000.0)
        request(first, lambda: None)
        key = next(iter(first._entries))
        self.client.pexpire(first._backend._key(first._remote_generation, key, "value"), 80)
        other = self.make_cache(wall_clock=lambda: 1000.0)
        self.assertEqual(request(other, lambda: "unexpected").status, "negative_hit")
        entry = next(iter(other._entries.values()))
        self.assertLessEqual(entry.hard_until - other._clock(), 0.08)
        time.sleep(0.1)
        self.assertEqual(request(other, lambda: "fresh").value, "fresh")

    def test_redis_value_without_physical_expiry_is_rejected(self):
        first = self.make_cache()
        request(first, lambda: "old")
        key = next(iter(first._entries))
        self.client.persist(first._backend._key(first._remote_generation, key, "value"))
        self.assertEqual(request(self.make_cache(), lambda: "rebuilt").value, "rebuilt")

    def test_clear_in_one_instance_invalidates_other_local_and_remote_caches(self):
        first, second = self.make_cache(), self.make_cache()
        request(first, lambda: "old")
        self.assertEqual(request(second, lambda: "unexpected").value, "old")
        first.clear()
        self.assertEqual(request(second, lambda: "new").value, "new")

    def test_late_leader_after_redis_lease_expiry_cannot_overwrite_new_result(self):
        first, second = self.make_cache(lease_seconds=0.06), self.make_cache(lease_seconds=0.06)
        started, finish = Event(), Event()

        def old():
            started.set()
            finish.wait(2)
            return "obsolete"

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(request, first, old)
            self.assertTrue(started.wait(1))
            time.sleep(0.1)
            self.assertEqual(request(second, lambda: "new").value, "new")
            finish.set()
            self.assertEqual(future.result(1).status, "bypassed")
        self.assertEqual(request(self.make_cache(), lambda: "unexpected").value, "new")

    def test_shared_logical_expiry_returns_old_then_refreshes(self):
        first = self.make_cache(ttl_seconds=0.05, ttl_jitter=0, stale_seconds=2)
        request(first, lambda: "old", allow_stale=True)
        time.sleep(0.08)
        second = self.make_cache(ttl_seconds=0.05, ttl_jitter=0, stale_seconds=2)
        started, finish = Event(), Event()

        def refresh():
            started.set()
            finish.wait(1)
            return "new"

        result = request(second, refresh, allow_stale=True)
        self.assertEqual((result.value, result.status), ("old", "stale"))
        self.assertTrue(started.wait(1))
        finish.set()
        self.assertTrue(eventually(lambda: second.snapshot()["in_flight"] == 0))
        self.assertEqual(request(second, lambda: "unexpected", allow_stale=True).value, "new")

    def test_lock_wait_timeout_does_not_query_source(self):
        cache = self.make_cache()
        cache._wait_seconds = 0.06
        key = cache._key(
            scope="public-owner",
            runtime_ref="runtime-1",
            version_ref="version-1",
            question="public-test",
        )
        generation = cache._backend.generation()
        cache._backend.acquire(generation, key, "other-worker", 1)
        compute = Mock(return_value="duplicate")
        with self.assertRaisesRegex(CacheBusyError, "CACHE_LOCK_WAIT_TIMEOUT"):
            request(cache, compute)
        compute.assert_not_called()

    def test_malformed_json_is_rebuilt(self):
        cache = self.make_cache()
        request(cache, lambda: "old")
        key = next(iter(cache._entries))
        redis_key = cache._backend._key(cache._remote_generation, key, "value")
        self.client.set(redis_key, "broken-json", ex=30)
        self.assertEqual(request(self.make_cache(), lambda: "rebuilt").value, "rebuilt")

    def test_modified_cached_value_cannot_pass_signature_verification(self):
        cache = self.make_cache()
        request(cache, lambda: "old")
        key = next(iter(cache._entries))
        redis_key = cache._backend._key(cache._remote_generation, key, "value")
        envelope = json.loads(self.client.get(redis_key))
        envelope["value"] = json.dumps("injected")
        self.client.set(redis_key, json.dumps(envelope), ex=30)
        other = self.make_cache()
        self.assertEqual(request(other, lambda: "clean").value, "clean")
        self.assertGreater(other.snapshot()["corrupt_entries"], 0)

    def test_swapping_envelopes_between_owners_fails_signature_verification(self):
        cache = self.make_cache()
        request(cache, lambda: "owner-a", scope="owner-a")
        request(cache, lambda: "owner-b", scope="owner-b")
        keys = list(cache._entries)
        a, b = [cache._backend._key(cache._remote_generation, key, "value") for key in keys]
        self.client.set(b, self.client.get(a), ex=30)
        self.assertEqual(
            request(self.make_cache(), lambda: "correct-b", scope="owner-b").value, "correct-b"
        )

    def test_different_runtime_or_version_does_not_reuse_a_value(self):
        cache = self.make_cache()
        request(cache, lambda: "old")
        for option in ({"scope": "other"}, {"version_ref": "v2"}, {"runtime_ref": "r2"}):
            with self.subTest(option=option):
                self.assertEqual(request(self.make_cache(), lambda: "new", **option).value, "new")

    def test_value_has_hard_expiry_and_does_not_persist_forever(self):
        cache = self.make_cache(ttl_seconds=0.04, ttl_jitter=0)
        request(cache, lambda: "old")
        time.sleep(0.07)
        self.assertEqual(request(self.make_cache(), lambda: "new").value, "new")

    def test_oversize_redis_payload_is_not_stored(self):
        self.backend.max_value_bytes = 30
        generation = self.backend.generation()
        self.backend.acquire(generation, "digest", "owner", 1)
        self.assertFalse(self.backend.store(generation, "digest", "owner", {"value": "x" * 100}, 1))
        self.assertIsNone(self.backend.read(generation, "digest"))

    def test_empty_or_invalid_envelopes_are_not_business_results(self):
        generation = self.backend.generation()
        for payload in (
            "[]",
            "null",
            "{}",
            '{"format":1,"value":"x","negative":false,"fresh_until":0,"hard_until":-1}',
        ):
            with self.subTest(payload=payload):
                self.client.set(self.backend._key(generation, "digest", "value"), payload, ex=10)
                self.assertIsNone(self.backend.read(generation, "digest"))

    def test_database_publication_during_old_fill_cannot_repopulate_shared_snapshot(self):
        with (
            tempfile.TemporaryDirectory(prefix="public-redis-knowledge-") as temporary,
            patch.dict(
                "os.environ",
                {
                    "QA_CORE_RESPONSE_CACHE_REDIS_URL": TEST_URL,
                    "QA_CORE_CACHE_HMAC_SECRET": PUBLIC_SECRET.decode(),
                },
            ),
        ):
            engine = create_engine(f"sqlite:///{Path(temporary) / 'public.sqlite3'}")
            metadata.create_all(engine)
            publisher = KnowledgeBasePublisher(engine)

            def publish(version, text):
                return publisher.publish(
                    version_key=version,
                    documents=(
                        KnowledgeDocumentInput(
                            source_name=version,
                            document_kind="POLICY",
                            text=text,
                            authorization_scope_ref="synthetic-only",
                        ),
                    ),
                )

            first, second = (
                DatabaseAuthorizedRagService(engine),
                DatabaseAuthorizedRagService(engine),
            )
            # 同时证明载荷超过 Redis 上限时，当前进程仍复用有界索引。
            first._snapshot_cache._backend.max_value_bytes = 128
            started, finish = Event(), Event()
            publish("public-v1", "签收后七天内可以申请退货。")

            def load(connection, version, now):
                snapshot = _load_knowledge_base(connection, version, now)
                if snapshot.version_key == "public-v1":
                    started.set()
                    finish.wait(3)
                return snapshot

            try:
                with (
                    patch("app.knowledge_store._load_knowledge_base", side_effect=load),
                    ThreadPoolExecutor(max_workers=1) as pool,
                ):
                    old = pool.submit(first.search, "退货")
                    self.assertTrue(started.wait(1))
                    result = publish("public-v2", "签收后十五天内可以申请退货。")
                    self.assertEqual(result.cache_cleanup_state, "completed")
                    self.assertIn("十五天", second.search("退货").text)
                    finish.set()
                    old.result(2)
                    self.assertEqual(first._snapshot_cache.snapshot()["entries"], 0)
                    self.assertIn("十五天", first.search("退货").text)
                    with patch(
                        "app.knowledge_store._load_knowledge_base",
                        side_effect=AssertionError("must reuse compiled index"),
                    ):
                        for _ in range(10):
                            self.assertIn("十五天", first.search("退货").text)
                    self.assertEqual(
                        second.search("退货").evidence.knowledge_base_version_key, "public-v2"
                    )
            finally:
                finish.set()
                first.close()
                second.close()
                engine.dispose()
