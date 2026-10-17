"""缓存故障、空值、逻辑过期、有界回源和提交顺序的公开合成回归。"""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from app import execution_records  # noqa: F401 - 公开合成数据库的外键依赖
from app.auth_bootstrap import metadata
from app.authorized_rag import AuthorizedRagError
from app.import_models import knowledge_base_version, knowledge_document_version
from app.knowledge_store import (
    DatabaseAuthorizedRagService,
    KnowledgeBasePublisher,
    KnowledgeDocumentInput,
    KnowledgeStoreError,
    _deserialize_snapshot,
    _knowledge_cache_namespace,
    _load_knowledge_base,
    _serialize_snapshot,
)
from app.query_response_cache import CacheBusyError, QueryResponseCache
from app.redis_cache import RedisCacheBackend, RedisCacheUnavailable, redis_backend_from_environment
from sqlalchemy import create_engine, select, update


def request(cache, compute, *, question="public-test", **options):
    arguments = dict(
        scope="public-owner",
        runtime_ref="runtime-1",
        version_ref="version-1",
        question=question,
        enabled_for_request=True,
        compute=compute,
        cacheable=lambda _: True,
    )
    arguments.update(options)
    return cache.get_or_compute(**arguments)


def eventually(predicate, seconds=2):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return False


class CacheReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.now = [100.0]
        self.cache = QueryResponseCache(
            ttl_seconds=10,
            ttl_jitter=0,
            stale_seconds=20,
            clock=lambda: self.now[0],
            wait_seconds=0.1,
            lease_seconds=1,
        )
        self.addCleanup(self.cache.close)

    def test_negative_result_expires_after_ninety_seconds(self):
        calls = Mock(return_value=None)
        self.cache._random = lambda: 0.5
        self.assertEqual(request(self.cache, calls).status, "miss")
        self.now[0] += 89
        self.assertEqual(request(self.cache, calls).status, "negative_hit")
        self.now[0] += 2
        self.assertEqual(request(self.cache, calls).status, "miss")
        self.assertEqual(calls.call_count, 2)

    def test_negative_jitter_clamps_to_sixty_and_one_hundred_twenty(self):
        for base, random_value, expected in [(60, 0, 60), (90, 0, 60), (90, 1, 120), (120, 1, 120)]:
            with self.subTest(base=base, random=random_value):
                cache = QueryResponseCache(
                    negative_ttl_seconds=base, random_value=lambda: random_value
                )
                request(cache, lambda: None)
                entry = next(iter(cache._entries.values()))
                self.assertAlmostEqual(entry.hard_until - entry.fresh_until, 0)
                self.assertAlmostEqual(entry.fresh_until - cache._clock(), expected, delta=0.1)
                cache.close()

    def test_negative_does_not_call_positive_cache_policy(self):
        policy = Mock(side_effect=AssertionError("policy expects a positive value"))
        self.assertIsNone(request(self.cache, lambda: None, cacheable=policy).value)
        policy.assert_not_called()

    def test_negative_never_returns_stale(self):
        self.cache._random = lambda: 0.5
        request(self.cache, lambda: None, allow_stale=True)
        self.now[0] += 91
        result = request(self.cache, lambda: "new", allow_stale=True)
        self.assertEqual((result.value, result.status), ("new", "miss"))

    def test_errors_are_not_negative_cached(self):
        failing = Mock(side_effect=TimeoutError("synthetic timeout"))
        for _ in range(3):
            with self.assertRaises(TimeoutError):
                request(self.cache, failing)
        self.assertEqual(failing.call_count, 3)
        self.assertEqual(self.cache.snapshot()["entries"], 0)

    def test_policy_errors_release_flight(self):
        with self.assertRaisesRegex(ValueError, "policy"):
            request(self.cache, lambda: "ok", cacheable=Mock(side_effect=ValueError("policy")))
        self.assertEqual(self.cache.snapshot()["in_flight"], 0)
        self.assertEqual(request(self.cache, lambda: "fixed").value, "fixed")

    def test_positive_expiry_is_jittered(self):
        cache = QueryResponseCache(ttl_seconds=100, ttl_jitter=0.2, clock=lambda: 0)
        self.addCleanup(cache.close)
        for value, expected in [(0, 80), (0.5, 100), (1, 120)]:
            cache._random = lambda: value
            request(cache, lambda: "value", question=str(value))
            self.assertEqual(next(reversed(cache._entries.values())).fresh_until, expected)

    def test_stale_return_is_immediate_and_refresh_is_singleflight(self):
        request(self.cache, lambda: "old", allow_stale=True)
        self.now[0] += 11
        started, finish = Event(), Event()
        calls = [0]

        def refresh():
            calls[0] += 1
            started.set()
            if not finish.wait(2):
                raise TimeoutError
            return "new"

        started_at = time.monotonic()
        self.assertEqual(request(self.cache, refresh, allow_stale=True).value, "old")
        self.assertLess(time.monotonic() - started_at, 0.15)
        self.assertTrue(started.wait(1))
        for _ in range(40):
            self.assertEqual(request(self.cache, refresh, allow_stale=True).status, "stale")
        finish.set()
        self.assertTrue(eventually(lambda: self.cache.snapshot()["in_flight"] == 0))
        self.assertEqual(calls[0], 1)
        self.assertEqual(request(self.cache, lambda: "unexpected").value, "new")

    def test_stale_refresh_failure_keeps_value_until_hard_expiry(self):
        request(self.cache, lambda: "old", allow_stale=True)
        self.now[0] += 11
        failing = Mock(side_effect=TimeoutError)
        self.assertEqual(request(self.cache, failing, allow_stale=True).value, "old")
        self.assertTrue(eventually(lambda: self.cache.snapshot()["refresh_failures"] == 1))
        self.now[0] += 20
        with self.assertRaises(TimeoutError):
            request(self.cache, failing, allow_stale=True)
        self.assertEqual(self.cache.snapshot()["entries"], 0)

    def test_stale_requires_explicit_permission_on_read(self):
        request(self.cache, lambda: "old", allow_stale=True)
        self.now[0] += 11
        self.assertEqual(request(self.cache, lambda: "fresh").value, "fresh")

    def test_stale_never_crosses_version(self):
        request(self.cache, lambda: "old", allow_stale=True)
        self.now[0] += 11
        result = request(self.cache, lambda: "new", allow_stale=True, version_ref="version-2")
        self.assertEqual((result.value, result.status), ("new", "miss"))

    def test_refresh_threads_are_bounded(self):
        cache = QueryResponseCache(
            ttl_seconds=1, ttl_jitter=0, clock=lambda: self.now[0], max_refreshes=1
        )
        self.addCleanup(cache.close)
        for question in ("one", "two"):
            request(cache, lambda: "old", question=question, allow_stale=True)
        self.now[0] += 2
        started, finish = Event(), Event()

        def refresh():
            started.set()
            finish.wait(2)
            return "new"

        request(cache, refresh, question="one", allow_stale=True)
        self.assertTrue(started.wait(1))
        other = Mock(return_value="other")
        self.assertEqual(request(cache, other, question="two", allow_stale=True).status, "stale")
        other.assert_not_called()
        finish.set()
        self.assertTrue(eventually(lambda: cache.snapshot()["in_flight"] == 0))

    def test_wait_timeout_never_starts_another_source_load(self):
        started, finish = Event(), Event()

        def leader():
            started.set()
            finish.wait(2)
            return "leader"

        with ThreadPoolExecutor(max_workers=2) as pool:
            future = pool.submit(request, self.cache, leader)
            self.assertTrue(started.wait(1))
            follower = Mock(return_value="duplicate")
            with self.assertRaisesRegex(CacheBusyError, "CACHE_WAIT_TIMEOUT"):
                request(self.cache, follower)
            follower.assert_not_called()
            finish.set()
            self.assertEqual(future.result(1).value, "leader")

    def test_leader_exception_is_shared_with_waiters(self):
        started, finish = Event(), Event()

        def leader():
            started.set()
            finish.wait(2)
            raise ValueError("source unavailable")

        with ThreadPoolExecutor(max_workers=12) as pool:
            first = pool.submit(request, self.cache, leader)
            self.assertTrue(started.wait(1))
            follower = Mock(return_value="duplicate")
            futures = [pool.submit(request, self.cache, follower) for _ in range(10)]
            time.sleep(0.02)
            finish.set()
            for future in [first, *futures]:
                with self.assertRaisesRegex(ValueError, "source unavailable"):
                    future.result(1)
        follower.assert_not_called()

    def test_expired_leader_cannot_overwrite_successor(self):
        started, finish = Event(), Event()

        def old():
            started.set()
            finish.wait(2)
            return "old"

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(request, self.cache, old)
            self.assertTrue(started.wait(1))
            self.now[0] += 2
            self.assertEqual(request(self.cache, lambda: "successor").value, "successor")
            finish.set()
            self.assertEqual(future.result(1).status, "bypassed")
        self.assertEqual(request(self.cache, lambda: "unexpected").value, "successor")

    def test_clear_during_refresh_prevents_old_writeback(self):
        started, finish = Event(), Event()
        request(self.cache, lambda: "old", allow_stale=True)
        self.now[0] += 11

        def refresh():
            started.set()
            finish.wait(2)
            return "obsolete"

        request(self.cache, refresh, allow_stale=True)
        self.assertTrue(started.wait(1))
        self.cache.clear()
        request(self.cache, lambda: "current")
        finish.set()
        self.assertTrue(eventually(lambda: self.cache._refreshes.acquire(blocking=False)))
        self.cache._refreshes.release()
        self.assertEqual(request(self.cache, lambda: "unexpected").value, "current")

    def test_concurrent_distinct_loads_have_a_hard_limit(self):
        cache = QueryResponseCache(max_concurrent_loads=1, wait_seconds=0.05)
        self.addCleanup(cache.close)
        started, finish = Event(), Event()

        def load():
            started.set()
            finish.wait(2)
            return "one"

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(request, cache, load, question="one")
            self.assertTrue(started.wait(1))
            other = Mock(return_value="two")
            with self.assertRaisesRegex(CacheBusyError, "CACHE_LOAD_LIMIT"):
                request(cache, other, question="two")
            other.assert_not_called()
            finish.set()
            first.result(1)
        self.assertEqual(cache.snapshot()["in_flight"], 0)

    def test_inflight_key_capacity_is_bounded(self):
        cache = QueryResponseCache(max_inflight=1)
        self.addCleanup(cache.close)
        started, finish = Event(), Event()

        def load():
            started.set()
            finish.wait(2)
            return "ok"

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(request, cache, load)
            self.assertTrue(started.wait(1))
            with self.assertRaisesRegex(CacheBusyError, "CACHE_INFLIGHT_LIMIT"):
                request(cache, lambda: "other", question="other")
            finish.set()
            future.result(1)

    def test_byte_quota_evicts_old_values(self):
        cache = QueryResponseCache(max_bytes=15)
        self.addCleanup(cache.close)
        for question in ("one", "two", "three"):
            request(cache, lambda: "12345678", question=question)
        self.assertEqual(cache.snapshot()["entries"], 1)
        self.assertLessEqual(cache.snapshot()["bytes"], 15)
        self.assertEqual(cache.snapshot()["evictions"], 2)

    def test_oversize_value_is_returned_without_storage(self):
        cache = QueryResponseCache(max_bytes=10)
        self.addCleanup(cache.close)
        result = request(cache, lambda: "x" * 100)
        self.assertEqual(result.value, "x" * 100)
        self.assertEqual(result.status, "bypassed")
        self.assertEqual(cache.snapshot()["bytes"], 0)

    def test_mutating_returned_values_does_not_change_cache(self):
        result = request(self.cache, lambda: {"rows": [1]})
        result.value["rows"].append(2)
        hit = request(self.cache, lambda: None)
        hit.value["rows"].append(3)
        self.assertEqual(request(self.cache, lambda: None).value, {"rows": [1]})

    def test_serialization_failure_preserves_successful_business_result(self):
        value = object()
        result = request(self.cache, lambda: value)
        self.assertIs(result.value, value)
        self.assertEqual(result.status, "bypassed")
        self.assertEqual(self.cache.snapshot()["in_flight"], 0)

    def test_memory_cache_retains_typed_pydantic_responses(self):
        from app.schemas import ChatResponse

        response = ChatResponse(answer="public-answer", sources=[], session_id="public-session")
        first = request(self.cache, lambda: response)
        second = request(self.cache, lambda: None)
        self.assertEqual((first.status, second.status), ("miss", "hit"))
        self.assertIsInstance(second.value, ChatResponse)
        self.assertEqual(second.value.answer, "public-answer")

    def test_invalid_serializer_output_is_bypassed(self):
        cache = QueryResponseCache(serializer=lambda _: b"invalid")
        self.addCleanup(cache.close)
        self.assertEqual(request(cache, lambda: "valid").status, "bypassed")

    def test_nan_payload_is_not_serialized(self):
        result = request(self.cache, lambda: float("nan"))
        self.assertEqual(result.status, "bypassed")

    def test_unicode_and_whitespace_normalize_consistently(self):
        request(self.cache, lambda: "one", question="Ａ  B\n C")
        self.assertEqual(request(self.cache, lambda: "two", question="A B C").value, "one")

    def test_separator_injection_does_not_collapse_keys(self):
        args = dict(scope="a|b", runtime_ref="c", version_ref="d", question="e")
        a = self.cache._key(**args)
        args.update(scope="a", runtime_ref="b|c")
        self.assertNotEqual(a, self.cache._key(**args))

    def test_keys_and_statistics_contain_no_raw_business_text(self):
        request(self.cache, lambda: "private answer", question="private question")
        self.assertNotIn("private", repr(self.cache.snapshot()))
        self.assertNotIn("private", repr(list(self.cache._entries)))

    def test_close_rejects_further_requests(self):
        self.cache.close()
        with self.assertRaisesRegex(CacheBusyError, "CACHE_CLOSED"):
            request(self.cache, lambda: "value")

    def test_invalid_numeric_configuration_is_rejected(self):
        configurations = [
            {"ttl_seconds": float("nan")},
            {"ttl_seconds": float("inf")},
            {"ttl_seconds": 0},
            {"negative_ttl_seconds": 59},
            {"negative_ttl_seconds": 121},
            {"negative_ttl_seconds": float("nan")},
            {"ttl_jitter": -0.1},
            {"ttl_jitter": 0.6},
            {"stale_seconds": 601},
            {"lease_seconds": 0},
            {"lease_seconds": float("inf")},
            {"max_inflight": 0},
            {"max_refreshes": 0},
            {"max_bytes": True},
            {"wait_seconds": float("nan")},
        ]
        for configuration in configurations:
            with self.subTest(configuration=configuration), self.assertRaises(ValueError):
                QueryResponseCache(**configuration)

    def test_shared_redis_requires_a_random_shared_secret(self):
        with patch.dict(
            "os.environ",
            {
                "QA_CORE_RESPONSE_CACHE_REDIS_URL": "redis://127.0.0.1:6399",
                "QA_CORE_CACHE_HMAC_SECRET": "short",
            },
        ):
            with self.assertRaisesRegex(ValueError, "HMAC_SECRET_REQUIRED"):
                redis_backend_from_environment("test")

    def test_cache_connection_has_no_implicit_retry_and_has_finite_timeouts(self):
        with patch.dict(
            "os.environ",
            {
                "QA_CORE_RESPONSE_CACHE_REDIS_URL": "redis://127.0.0.1:6399",
                "QA_CORE_CACHE_HMAC_SECRET": "public-test-secret-at-least-32-bytes",
            },
        ):
            backend = redis_backend_from_environment("public-test")
        self.addCleanup(backend.close)
        options = backend.client.connection_pool.connection_kwargs
        self.assertEqual(options["retry"].get_retries(), 0)
        self.assertEqual(options["socket_timeout"], 0.3)
        self.assertEqual(options["socket_connect_timeout"], 0.3)
        self.assertEqual(backend.client.connection_pool.max_connections, 64)
        self.assertEqual(backend.client.connection_pool.timeout, 0.3)

    def test_closed_redis_backend_cannot_reopen_connections(self):
        client = Mock()
        backend = RedisCacheBackend(client, namespace="public-test")
        backend.close()
        with self.assertRaisesRegex(RedisCacheUnavailable, "CACHE_REDIS_CLOSED"):
            backend.generation()
        client.get.assert_not_called()
        client.connection_pool.disconnect.assert_called_once()

    def test_explicit_memory_override_keeps_redis_disabled(self):
        with patch.dict(
            "os.environ", {"QA_CORE_RESPONSE_CACHE_REDIS_URL": "redis://outside.invalid:6379"}
        ):
            cache = QueryResponseCache.from_environment(backend=None)
        self.addCleanup(cache.close)
        self.assertEqual(request(cache, lambda: "valid").status, "miss")
        self.assertEqual(cache.snapshot()["backend"], "memory")

    def test_response_cache_tracks_the_active_assistant_knowledge_version(self):
        from app import main

        revision = ["active-v1"]
        service = Mock()
        service.cache_revision.side_effect = lambda: revision[0]
        with (
            patch.object(main, "authorized_rag", None),
            patch.object(main.assistant, "authorized_rag", service),
        ):
            first = request(
                self.cache, lambda: "old", version_ref=main._response_cache_version_ref()
            )
            revision[0] = "active-v2"
            second = request(
                self.cache, lambda: "new", version_ref=main._response_cache_version_ref()
            )
        self.assertEqual((first.value, second.value), ("old", "new"))
        self.assertEqual(second.status, "miss")

    def test_redis_url_is_restricted_to_local_transports(self):
        for url in ("https://localhost", "redis://example.com:6379", "unix:relative"):
            with (
                self.subTest(url=url),
                patch.dict("os.environ", {"QA_CORE_RESPONSE_CACHE_REDIS_URL": url}),
                self.assertRaises(ValueError),
            ):
                redis_backend_from_environment("test")

    def test_redis_circuit_breaker_bounds_retries(self):
        client = Mock()
        client.get.side_effect = OSError("synthetic connection failure")
        backend = RedisCacheBackend(client, namespace="test", clock=lambda: self.now[0])
        for _ in range(20):
            with self.assertRaises(RedisCacheUnavailable):
                backend.generation()
        self.assertEqual(client.get.call_count, 1)
        self.assertEqual(backend.failures, 1)

    def test_invalid_redis_generation_is_rotated(self):
        for value in (b"\xff", b"bad", None, 123):
            with self.subTest(value=value):
                client = Mock()
                client.get.return_value = value
                backend = RedisCacheBackend(client, namespace="test")
                generation = backend.generation()
                self.assertEqual(len(generation), 32)
                int(generation, 16)

    def test_failed_cache_invalidation_is_visible_and_cannot_be_ready(self):
        backend = Mock()
        backend.invalidate.side_effect = RedisCacheUnavailable("synthetic outage")
        cache = QueryResponseCache(backend=backend)
        self.addCleanup(cache.close)
        cache._redis_online = True
        self.assertFalse(cache.clear())
        self.assertEqual(cache.snapshot()["redis_state"], "unavailable")
        self.assertFalse(cache.snapshot()["redis_online"])

    def test_readiness_redis_probe_has_no_implicit_retry(self):
        from app.readiness import _pilot_redis_component

        client = Mock()
        client.ping.return_value = True
        with (
            patch.dict("os.environ", {"QA_CORE_REDIS_URL": "redis://127.0.0.1:6399"}),
            patch("app.readiness.redis.Redis.from_url", return_value=client) as factory,
        ):
            self.assertEqual(_pilot_redis_component().state, "READY")
        self.assertEqual(factory.call_args.kwargs["retry"].get_retries(), 0)

    def test_cache_observability_exposes_only_aggregates(self):
        from app.main import get_cache_observability

        with patch("app.main._feedback_actor", return_value="public-owner"):
            snapshot = get_cache_observability(None)
        self.assertIn("configuration", snapshot["query_response"])
        self.assertNotIn("question", snapshot)
        self.assertNotIn("secret", json.dumps(snapshot))

    def test_fastapi_chat_overload_returns_503_and_retry_after(self):
        from app import main
        from fastapi.testclient import TestClient

        with (
            patch.object(main, "auth_service", None),
            patch.object(
                main, "_run_chat_with_document", side_effect=CacheBusyError("internal load limit")
            ),
        ):
            client = TestClient(main.app, raise_server_exceptions=False)
            self.addCleanup(client.close)
            response = client.post("/api/v1/chat", json={"question": "public question"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.headers["retry-after"], "1")
        self.assertNotIn("internal load limit", response.text)

    def test_sse_overload_is_controlled_and_cleans_active_turn(self):
        from app import main
        from fastapi.testclient import TestClient

        with (
            patch.object(main, "auth_service", None),
            patch.object(
                main, "_run_chat_with_document", side_effect=CacheBusyError("internal load limit")
            ),
        ):
            client = TestClient(main.app, raise_server_exceptions=False)
            self.addCleanup(client.close)
            response = client.post(
                "/api/v1/chat/stream",
                json={
                    "question": "public question",
                    "client_turn_id": "00000000-0000-4000-8000-000000000091",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("event: error", response.text)
        self.assertIn('"retry_after_seconds":1', response.text)
        self.assertNotIn("internal load limit", response.text)
        self.assertFalse(
            any(
                key[1] == "00000000-0000-4000-8000-000000000091"
                for key in main._active_chat_streams
            )
        )

    def test_cache_busy_http_response_is_controlled(self):
        import asyncio

        from app.main import cache_capacity_error
        from starlette.requests import Request

        response = asyncio.run(
            cache_capacity_error(Request({"type": "http"}), CacheBusyError("internal detail"))
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.headers["retry-after"], "1")
        self.assertNotIn("internal detail", response.body.decode())


class KnowledgeCacheReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.engine = create_engine(f"sqlite:///{Path(self.directory.name) / 'public.sqlite3'}")
        metadata.create_all(self.engine)
        self.addCleanup(self.engine.dispose)
        self.publisher = KnowledgeBasePublisher(self.engine)
        self.service = DatabaseAuthorizedRagService(self.engine)
        self.addCleanup(self.service.close)

    def publish(self, key="public-v1", text="签收后七天内可以申请退货。", **options):
        return self.publisher.publish(
            version_key=key,
            documents=(
                KnowledgeDocumentInput(
                    source_name=key,
                    document_kind="POLICY",
                    text=text,
                    authorization_scope_ref="public-test-only",
                    **options,
                ),
            ),
        )

    def test_repeated_queries_load_body_and_vectors_once(self):
        self.publish()
        with patch(
            "app.knowledge_store._load_knowledge_base", wraps=_load_knowledge_base
        ) as loader:
            for _ in range(20):
                self.assertIn("七天", self.service.search("退货").text)
        self.assertEqual(loader.call_count, 1)
        self.assertEqual(self.service.cache_snapshot()["compiled"]["hits"], 19)
        self.assertGreater(self.service.cache_snapshot()["compiled"]["bytes"], 100)

    def test_snapshot_capacity_bypass_does_not_repeat_database_load_for_compiled_hits(self):
        self.publish()
        self.service._snapshot_cache._max_bytes = 1
        with patch(
            "app.knowledge_store._load_knowledge_base", wraps=_load_knowledge_base
        ) as loader:
            for _ in range(20):
                self.assertIn("七天", self.service.search("退货").text)
        self.assertEqual(loader.call_count, 1)
        self.assertEqual(self.service.cache_snapshot()["snapshot"]["entries"], 0)
        self.assertEqual(self.service.cache_snapshot()["compiled"]["hits"], 19)

    def test_absent_knowledge_is_negative_cached_without_repeat_sql(self):
        with patch.object(
            self.service, "_read_descriptor", wraps=self.service._read_descriptor
        ) as reader:
            for _ in range(20):
                with self.assertRaisesRegex(AuthorizedRagError, "MISSING_AUTHORIZED_DOCUMENTS"):
                    self.service.search("退货")
        self.assertEqual(reader.call_count, 1)
        self.assertEqual(self.service.cache_snapshot()["metadata"]["negative_hits"], 19)

    def test_publishing_invalidates_an_absent_knowledge_result_immediately(self):
        self.assertEqual(self.service.cache_revision(), "none")
        self.publish()
        self.assertNotEqual(self.service.cache_revision(), "none")
        self.assertIn("七天", self.service.search("退货").text)

    def test_new_version_invalidates_snapshot_and_compiled_index(self):
        self.publish()
        first_revision = self.service.cache_revision()
        self.service.search("退货")
        self.publish("public-v2", "签收后十五天内可以申请退货。")
        result = self.service.search("退货")
        self.assertNotEqual(first_revision, self.service.cache_revision())
        self.assertIn("十五天", result.text)
        self.assertNotIn("七天", result.text)
        self.assertEqual(result.evidence.knowledge_base_version_key, "public-v2")

    def test_authorization_revocation_cannot_hit_old_snapshot(self):
        self.publish()
        self.service.search("退货")
        with self.engine.begin() as connection:
            connection.execute(
                update(knowledge_document_version).values(authorization_state="revoked")
            )
        with patch(
            "app.knowledge_store._load_knowledge_base",
            side_effect=AssertionError("must reject before body load"),
        ):
            for _ in range(20):
                with self.assertRaisesRegex(AuthorizedRagError, "MISSING_AUTHORIZED_DOCUMENTS"):
                    self.service.search("退货")

    def test_revocation_during_shared_descriptor_read_rechecks_waiting_request(self):
        self.publish()
        self.service.search("退货")
        original = self.service._read_descriptor
        started, finish, follower_started = Event(), Event(), Event()
        calls = [0]

        def read():
            calls[0] += 1
            result = original()
            if calls[0] == 1:
                started.set()
                finish.wait(2)
            return result

        def follower():
            follower_started.set()
            return self.service.search("退货")

        with (
            patch.object(self.service, "_read_descriptor", side_effect=read),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            old = pool.submit(self.service.search, "退货")
            self.assertTrue(started.wait(1))
            with self.engine.begin() as connection:
                connection.execute(
                    update(knowledge_document_version).values(authorization_state="revoked")
                )
            new = pool.submit(follower)
            self.assertTrue(follower_started.wait(1))
            time.sleep(0.02)
            finish.set()
            old.result(1)
            with self.assertRaises(AuthorizedRagError):
                new.result(1)
        self.assertGreaterEqual(calls[0], 2)

    def test_document_retirement_cannot_hit_old_snapshot(self):
        self.publish()
        self.service.search("退货")
        with self.engine.begin() as connection:
            connection.execute(
                update(knowledge_document_version).values(retired_at=datetime.now(UTC))
            )
        with self.assertRaises(AuthorizedRagError):
            self.service.search("退货")

    def test_effective_until_change_cannot_hit_old_snapshot(self):
        self.publish(effective_until=datetime.now(UTC) + timedelta(days=1))
        self.service.search("退货")
        with self.engine.begin() as connection:
            connection.execute(
                update(knowledge_document_version).values(
                    effective_until=datetime.now(UTC) - timedelta(seconds=1)
                )
            )
        with self.assertRaises(AuthorizedRagError):
            self.service.search("退货")

    def test_effective_time_transition_changes_revision_without_database_write(self):
        instant = datetime.now(UTC)
        self.publish(effective_until=instant + timedelta(seconds=20))
        with patch.object(self.service, "_now") as clock:
            clock.return_value = instant + timedelta(seconds=1)
            before = self.service.cache_revision()
            self.service.search("退货")
            clock.return_value = instant + timedelta(seconds=21)
            self.assertNotEqual(before, self.service.cache_revision())
            with self.assertRaises(AuthorizedRagError):
                self.service.search("退货")

    def test_database_commit_precedes_cache_invalidation(self):
        observed = []

        def invalidate():
            with self.engine.connect() as connection:
                observed.extend(
                    connection.execute(select(knowledge_base_version.c.version_key)).scalars()
                )

        self.publisher.cache_invalidator = invalidate
        self.publish()
        self.assertEqual(observed, ["public-v1"])

    def test_validation_failure_does_not_invalidate(self):
        callback = Mock()
        self.publisher.cache_invalidator = callback
        with self.assertRaises(KnowledgeStoreError):
            self.publish(key="!")
        callback.assert_not_called()

    def test_transaction_rollback_does_not_invalidate(self):
        callback = Mock()
        self.publisher.cache_invalidator = callback
        with patch(
            "app.knowledge_store._persist_knowledge_vector_index",
            side_effect=ValueError("synthetic failure"),
        ):
            with self.assertRaises(ValueError):
                self.publish()
        callback.assert_not_called()
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(select(knowledge_base_version)).all(), [])

    def test_cache_failure_does_not_undo_committed_database(self):
        self.publisher.cache_invalidator = Mock(side_effect=RedisCacheUnavailable("unavailable"))
        result = self.publish()
        self.assertEqual(result.cache_cleanup_state, "best_effort_failed")
        with self.engine.connect() as connection:
            self.assertEqual(
                connection.execute(select(knowledge_base_version.c.version_key)).scalar_one(),
                "public-v1",
            )

    def test_snapshot_roundtrip_preserves_content_vectors_and_citations(self):
        result = self.publish()
        with self.engine.connect() as connection:
            snapshot = _load_knowledge_base(
                connection, result.knowledge_base_version_id, datetime.now(UTC)
            )
        encoded = _serialize_snapshot(snapshot)
        restored = _deserialize_snapshot(encoded)
        self.assertEqual(snapshot, restored)
        self.assertNotIn("pickle", encoded)
        self.assertIsInstance(json.loads(encoded), dict)

    def test_concurrent_queries_load_the_snapshot_once(self):
        self.publish()
        with patch(
            "app.knowledge_store._load_knowledge_base", wraps=_load_knowledge_base
        ) as loader:
            with ThreadPoolExecutor(max_workers=24) as pool:
                results = list(pool.map(lambda _: self.service.search("退货"), range(120)))
        self.assertEqual(loader.call_count, 1)
        self.assertTrue(all("七天" in result.text for result in results))

    def test_metadata_database_error_is_not_cached_as_absence(self):
        with patch.object(self.service, "_read_descriptor", side_effect=TimeoutError) as reader:
            for _ in range(2):
                with self.assertRaises(TimeoutError):
                    self.service.cache_revision()
        self.assertEqual(reader.call_count, 2)

    def test_database_password_rotation_does_not_change_cache_namespace(self):
        from types import SimpleNamespace

        from sqlalchemy.engine import make_url

        first = SimpleNamespace(
            url=make_url("postgresql://public-reader:public-test-a@localhost/public")
        )
        second = SimpleNamespace(
            url=make_url("postgresql://public-reader:public-test-b@localhost/public")
        )
        self.assertEqual(_knowledge_cache_namespace(first), _knowledge_cache_namespace(second))
