"""隔离 Redis + 公开合成 SQLite 的多进程/高并发缓存压力检查。"""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing
import os
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier, Event, Lock
from uuid import uuid4

import redis
from app import execution_records  # noqa: F401 - 完整注册临时合成库外键表
from app.auth_bootstrap import metadata
from app.knowledge_store import (
    DatabaseAuthorizedRagService,
    KnowledgeBasePublisher,
    KnowledgeDocumentInput,
    _load_knowledge_base,
)
from app.query_response_cache import CacheBusyError, QueryResponseCache
from app.redis_cache import RedisCacheBackend, cache_redis_client
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy import create_engine

PUBLIC_SECRET = b"public-synthetic-cache-pressure-secret-only-2026"


def cache_for(url, namespace, **options):
    client = cache_redis_client(url)
    return QueryResponseCache(
        namespace=namespace,
        backend=RedisCacheBackend(client, namespace=namespace),
        secret=PUBLIC_SECRET,
        wait_seconds=5,
        **options,
    )


def request(cache, compute, *, question="public-synthetic-question", **options):
    return cache.get_or_compute(
        scope="public-owner",
        runtime_ref="synthetic-runtime-v1",
        version_ref="synthetic-data-v1",
        question=question,
        enabled_for_request=True,
        compute=compute,
        cacheable=lambda _: True,
        **options,
    )


def summarize(name, rows, started, **extra):
    latencies = sorted(row[1] for row in rows)

    def percentile(p):
        return round(latencies[max(0, math.ceil(len(latencies) * p) - 1)], 3)

    elapsed = time.perf_counter() - started
    statuses = {
        status: sum(row[0] == status for row in rows) for status in sorted({row[0] for row in rows})
    }
    return dict(
        scenario=name,
        requests=len(rows),
        elapsed_seconds=round(elapsed, 3),
        requests_per_second=round(len(rows) / elapsed, 1),
        latency_ms={"p50": percentile(0.5), "p95": percentile(0.95), "p99": percentile(0.99)},
        statuses=statuses,
        unexpected_errors=0,
        **extra,
    )


def threaded(url, *, negative=False):
    namespace = "public-pressure-" + uuid4().hex
    caches = [cache_for(url, namespace) for _ in range(4)]
    barrier, mutex = Barrier(96), Lock()
    calls = [0]

    def load():
        with mutex:
            calls[0] += 1
        time.sleep(0.04)
        return None if negative else {"answer": "synthetic-value"}

    def worker(index):
        barrier.wait(10)
        rows = []
        for _ in range(8 if negative else 16):
            started = time.perf_counter()
            result = request(caches[index % 4], load)
            assert result.value == (None if negative else {"answer": "synthetic-value"})
            rows.append((result.status, (time.perf_counter() - started) * 1000))
        return rows

    started = time.perf_counter()
    try:
        with ThreadPoolExecutor(max_workers=96) as pool:
            rows = [row for group in pool.map(worker, range(96)) for row in group]
        assert calls[0] == 1, f"source loads: {calls[0]}"
        return summarize(
            "negative_hot_key" if negative else "cold_and_hot_key",
            rows,
            started,
            concurrency=96,
            cache_instances=4,
            source_loads=calls[0],
        )
    finally:
        for cache in caches:
            cache.close()


def process_worker(arguments):
    url, namespace, start_at, worker_index = arguments
    client = redis.Redis.from_url(url, socket_timeout=0.5)
    cache = cache_for(url, namespace)
    count_key = namespace + ":public-source-load-count"

    def load():
        client.incr(count_key)
        time.sleep(0.08)
        return "public-multiprocess-value"

    def worker(index):
        while time.time() < start_at:
            time.sleep(0.005)
        rows = []
        for _ in range(30):
            started = time.perf_counter()
            result = request(cache, load)
            assert result.value == "public-multiprocess-value"
            rows.append((result.status, (time.perf_counter() - started) * 1000))
        return rows

    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            return [row for group in pool.map(worker, range(8)) for row in group]
    finally:
        cache.close()
        client.close()


def multiprocess(url):
    namespace = "public-process-" + uuid4().hex
    client = redis.Redis.from_url(url, socket_timeout=0.5)
    started = time.perf_counter()
    try:
        with ProcessPoolExecutor(
            max_workers=4, mp_context=multiprocessing.get_context("spawn")
        ) as pool:
            arguments = [(url, namespace, time.time() + 2, index) for index in range(4)]
            rows = [row for group in pool.map(process_worker, arguments) for row in group]
        calls = int(client.get(namespace + ":public-source-load-count"))
        assert calls == 1, f"multiprocess source loads: {calls}"
        return summarize(
            "multiprocess_shared_key",
            rows,
            started,
            processes=4,
            concurrency=32,
            source_loads=calls,
        )
    finally:
        client.close()


def logical_expiry(url):
    cache = cache_for(
        url, "public-stale-" + uuid4().hex, ttl_seconds=0.05, ttl_jitter=0, stale_seconds=2
    )
    request(cache, lambda: "old", allow_stale=True)
    time.sleep(0.08)
    started_refresh, finish = Event(), Event()
    calls = [0]

    def refresh():
        calls[0] += 1
        started_refresh.set()
        assert finish.wait(3)
        return "new"

    barrier = Barrier(96)

    def worker(index):
        barrier.wait(5)
        started = time.perf_counter()
        result = request(cache, refresh, allow_stale=True)
        assert result.value == "old" and result.status == "stale"
        return result.status, (time.perf_counter() - started) * 1000

    started = time.perf_counter()
    try:
        with ThreadPoolExecutor(max_workers=96) as pool:
            rows = list(pool.map(worker, range(96)))
        assert started_refresh.wait(1)
        finish.set()
        deadline = time.monotonic() + 2
        while cache.snapshot()["in_flight"] and time.monotonic() < deadline:
            time.sleep(0.005)
        assert calls[0] == 1
        assert request(cache, lambda: "unexpected", allow_stale=True).value == "new"
        return summarize(
            "logical_expiry_single_refresh", rows, started, concurrency=96, refresh_loads=calls[0]
        )
    finally:
        finish.set()
        cache.close()


def bounded_avalanche(url):
    cache = cache_for(
        url, "public-avalanche-" + uuid4().hex, max_concurrent_loads=8, max_inflight=128
    )
    barrier, mutex = Barrier(96), Lock()
    calls, current, peak = [0], [0], [0]

    def load():
        with mutex:
            calls[0] += 1
            current[0] += 1
            peak[0] = max(peak[0], current[0])
        try:
            time.sleep(0.35)
            return "public-value"
        finally:
            with mutex:
                current[0] -= 1

    # 最坏情况：全部键冷启动（比随机过期更严格），检查回源峰值。
    def worker(index):
        barrier.wait(5)
        started = time.perf_counter()
        try:
            result = request(cache, load, question=f"cold-{index}")
            assert result.value == "public-value"
            status = result.status
        except CacheBusyError:
            status = "controlled_busy"
        return status, (time.perf_counter() - started) * 1000

    started = time.perf_counter()
    try:
        with ThreadPoolExecutor(max_workers=96) as pool:
            rows = list(pool.map(worker, range(96)))
        successes = sum(row[0] == "miss" for row in rows)
        rejected = sum(row[0] == "controlled_busy" for row in rows)
        # 调度允许多个波次进入；约束的是同时回源数，而不是总共只能服务八个键。
        assert peak[0] <= 8 and calls[0] == successes and successes + rejected == 96
        assert rejected > 0
        assert cache.snapshot()["in_flight"] == 0
        assert request(cache, lambda: "recovered", question="after-overload").value == "recovered"
        return summarize(
            "all_keys_cold_avalanche",
            rows,
            started,
            concurrency=96,
            source_loads=calls[0],
            source_concurrency_peak=peak[0],
            source_concurrency_limit=8,
        )
    finally:
        cache.close()


def many_keys_capacity(url):
    cache = cache_for(url, "public-capacity-" + uuid4().hex, max_entries=16, max_bytes=32_000)
    barrier, mutex = Barrier(64), Lock()
    calls = [0] * 400
    catalog = [
        {"id": index, "amount": index * 7 + 13, "description": "public-data-" * 180}
        for index in range(400)
    ]

    def worker(index):
        barrier.wait(10)
        rows = []
        for iteration in range(125):
            key = (index * 125 + iteration) % 400

            def load():
                with mutex:
                    calls[key] += 1
                time.sleep(0.001)
                return catalog[key]

            started = time.perf_counter()
            result = request(cache, load, question=f"synthetic-record-{key}")
            assert result.value == catalog[key]
            rows.append((result.status, (time.perf_counter() - started) * 1000))
        return rows

    started = time.perf_counter()
    try:
        with ThreadPoolExecutor(max_workers=64) as pool:
            rows = [row for group in pool.map(worker, range(64)) for row in group]
        snapshot = cache.snapshot()
        assert calls == [1] * 400, f"distinct source loads: {sum(calls)}"
        assert snapshot["entries"] <= 16 and snapshot["bytes"] <= 32_000
        assert snapshot["evictions"] > 0 and snapshot["in_flight"] == 0
        return summarize(
            "many_keys_eviction_capacity",
            rows,
            started,
            concurrency=64,
            distinct_keys=400,
            source_loads=sum(calls),
            byte_budget=32_000,
            retained_bytes=snapshot["bytes"],
            entry_limit=16,
            retained_entries=snapshot["entries"],
            evictions=snapshot["evictions"],
        )
    finally:
        cache.close()


def knowledge_database(url):
    # 只在临时合成进程里启用共享 Redis，绝不继承 Pilot 数据库配置。
    os.environ["QA_CORE_RESPONSE_CACHE_REDIS_URL"] = url
    os.environ["QA_CORE_CACHE_HMAC_SECRET"] = PUBLIC_SECRET.decode()
    from unittest.mock import patch

    with tempfile.TemporaryDirectory(prefix="public-cache-db-") as temporary:
        engine = create_engine(f"sqlite:///{Path(temporary) / 'public.sqlite3'}")
        metadata.create_all(engine)
        publisher = KnowledgeBasePublisher(engine)
        services = [DatabaseAuthorizedRagService(engine) for _ in range(4)]

        def publish(key, text):
            return publisher.publish(
                version_key=key,
                documents=(
                    KnowledgeDocumentInput(
                        source_name=key,
                        document_kind="POLICY",
                        text=text,
                        authorization_scope_ref="synthetic-only",
                    ),
                ),
            )

        publish("public-v1", "签收后七天内可以申请退货。")

        def worker(index):
            started = time.perf_counter()
            result = services[index % 4].search("退货")
            assert "七天" in result.text
            return "correct", (time.perf_counter() - started) * 1000

        started = time.perf_counter()
        try:
            with patch(
                "app.knowledge_store._load_knowledge_base", wraps=_load_knowledge_base
            ) as loader:
                with ThreadPoolExecutor(max_workers=48) as pool:
                    rows = list(pool.map(worker, range(384)))
                body_loads = loader.call_count
                assert body_loads == 1, f"knowledge body/index loads: {body_loads}"
            publish("public-v2", "签收后十五天内可以申请退货。")
            for service in services:
                result = service.search("退货")
                assert "十五天" in result.text and "七天" not in result.text
                assert result.evidence.knowledge_base_version_key == "public-v2"
            return summarize(
                "sqlite_knowledge_and_publication",
                rows,
                started,
                concurrency=48,
                cache_instances=4,
                body_and_vector_loads=body_loads,
                metadata_permission_guards_retained=True,
                publication_new_version_checks=4,
            )
        finally:
            for service in services:
                service.close()
            engine.dispose()
            os.environ.pop("QA_CORE_RESPONSE_CACHE_REDIS_URL", None)
            os.environ.pop("QA_CORE_CACHE_HMAC_SECRET", None)


def http_application(url):
    os.environ["QA_CORE_RESPONSE_CACHE_REDIS_URL"] = url
    os.environ["QA_CORE_CACHE_HMAC_SECRET"] = PUBLIC_SECRET.decode()
    try:
        from app import main as application
        from benchmarks.run_query_response_cache_load import run_cache_load

        previous = application.query_response_cache
        application.query_response_cache = QueryResponseCache.from_environment(
            serializer=lambda value: value.model_dump_json(),
            deserializer=application.ChatResponse.model_validate_json,
        )
        try:
            result = run_cache_load()
            values = result["results"]
            assert values["runtime_calls"] == 1
            assert values["cache_aggregate"]["backend"] == "redis"
            assert values["cache_aggregate"]["redis_online"]
            return {
                "scenario": "fastapi_http_authenticated_redis",
                "requests": values["requests_total"],
                "concurrency": result["configuration"]["concurrency"],
                "source_loads": values["runtime_calls"],
                "statuses": values["cache_status_counts"],
                "latency_ms": values["latency_ms"],
                "elapsed_seconds": values["elapsed_seconds"],
                "requests_per_second": values["throughput_requests_per_second"],
                "unexpected_errors": 0,
                "authentication_and_csrf": True,
            }
        finally:
            application.query_response_cache.close()
            application.query_response_cache = previous
    finally:
        os.environ.pop("QA_CORE_RESPONSE_CACHE_REDIS_URL", None)
        os.environ.pop("QA_CORE_CACHE_HMAC_SECRET", None)


def http_knowledge_authorization(url):
    os.environ["QA_CORE_RESPONSE_CACHE_REDIS_URL"] = url
    os.environ["QA_CORE_CACHE_HMAC_SECRET"] = PUBLIC_SECRET.decode()
    from app import main as application
    from app.import_models import knowledge_document_version
    from benchmarks.run_query_response_cache_load import _login
    from scripts.run_kb_http_acceptance import _temporary_kb_server

    previous = application.query_response_cache
    application.query_response_cache = QueryResponseCache.from_environment(
        serializer=lambda value: value.model_dump_json(),
        deserializer=application.ChatResponse.model_validate_json,
    )
    rows = []
    started = time.perf_counter()
    try:
        with _temporary_kb_server() as base_url:
            client = _login(base_url)

            def publish(version, text):
                status, body = client.request(
                    "POST",
                    "/api/v1/knowledge-bases",
                    {
                        "version_key": version,
                        "documents": [
                            {
                                "source_name": version,
                                "document_kind": "POLICY",
                                "text": text,
                                "authorization_scope_ref": "public-http-synthetic-only",
                            }
                        ],
                    },
                    csrf=True,
                )
                assert status == 201 and body["cache_cleanup_state"] == "completed"
                return body

            def ask():
                now = time.perf_counter()
                status, body = client.request(
                    "POST",
                    "/api/v1/chat",
                    {
                        "question": "退货规则是什么",
                        "session_id": "public-cache-auth",
                    },
                    csrf=True,
                )
                assert status == 200
                rows.append((body["cache_status"], (time.perf_counter() - now) * 1000))
                return body

            first_version = publish("public-http-v1", "签收后七天内可以申请退货。")
            first, second = ask(), ask()
            assert "七天" in first["answer"] and "七天" in second["answer"]
            assert first["cache_status"] == "miss" and second["cache_status"] == "hit"
            assert (
                second["rag_evidence"]["knowledge_base_version_id"]
                == first_version["knowledge_base_version_id"]
            )
            with application.assistant.authorized_rag.engine.begin() as connection:
                connection.execute(
                    knowledge_document_version.update().values(authorization_state="revoked")
                )
            refused = ask()
            assert "七天" not in refused["answer"] and not refused["sources"]
            assert refused["cache_status"] == "bypassed"
            current_version = publish("public-http-v2", "签收后十五天内可以申请退货。")
            current = ask()
            assert "十五天" in current["answer"] and "七天" not in current["answer"]
            assert (
                current["rag_evidence"]["knowledge_base_version_id"]
                == current_version["knowledge_base_version_id"]
            )
        return summarize(
            "fastapi_knowledge_hit_revocation_and_publication",
            rows,
            started,
            concurrency=1,
            actual_sqlite_and_redis=True,
            cache_hit_verified=True,
            authorization_revocation_verified=True,
            new_publication_verified=True,
            publication_http_requests=2,
        )
    finally:
        application.query_response_cache.close()
        application.query_response_cache = previous
        os.environ.pop("QA_CORE_RESPONSE_CACHE_REDIS_URL", None)
        os.environ.pop("QA_CORE_CACHE_HMAC_SECRET", None)


def failure_recovery(url):
    namespace = "public-recovery-" + uuid4().hex
    cache = cache_for(url, namespace)
    cache._backend.recovery_seconds = 0
    cache._backend.client = redis.Redis.from_url(
        url, socket_timeout=0.1, socket_connect_timeout=0.1, retry=Retry(NoBackoff(), 0)
    )
    control = redis.Redis.from_url(url, socket_timeout=1)
    calls = [0]
    request(cache, lambda: "before-failure")
    control.execute_command("CLIENT", "PAUSE", 500, "ALL")

    def load():
        calls[0] += 1
        return "during-failure"

    started = time.perf_counter()
    rows = []
    try:
        for _ in range(3):
            now = time.perf_counter()
            result = request(cache, load)
            assert result.value == "during-failure"
            rows.append((result.status, (time.perf_counter() - now) * 1000))
        assert calls[0] == 1
        time.sleep(0.6)
        result = request(cache, lambda: "after-recovery")
        assert result.value == "after-recovery", "old shared value must be invalidated on recovery"
        assert cache.snapshot()["redis_online"]
        return summarize(
            "redis_pause_fallback_and_recovery",
            rows,
            started,
            outage_source_loads=calls[0],
            recovery_value_verified=True,
            redis_errors=cache.snapshot()["redis_errors"],
        )
    finally:
        cache.close()
        control.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    url = os.getenv("QA_CORE_CACHE_TEST_REDIS_URL", "")
    if not url.startswith("unix:///private/tmp/qcr-") or os.getenv("QA_CORE_TESTING") != "true":
        raise RuntimeError("ISOLATED_CACHE_RUNNER_REQUIRED")
    client = redis.Redis.from_url(url, socket_timeout=0.5)
    version = client.info("server")["redis_version"]
    client.close()
    scenarios = [
        threaded(url),
        threaded(url, negative=True),
        multiprocess(url),
        logical_expiry(url),
        bounded_avalanche(url),
        many_keys_capacity(url),
        knowledge_database(url),
        http_application(url),
        http_knowledge_authorization(url),
        failure_recovery(url),
    ]
    result = dict(
        measured_at=datetime.now(UTC).isoformat(),
        redis_version=version,
        environment={
            "isolated_unix_socket": True,
            "persistence": False,
            "public_synthetic_only": True,
            "external_ai": False,
            "pilot_data": False,
        },
        scenarios=scenarios,
        limitations=[
            "local synthetic load is not production capacity or SLA",
            "permission/version metadata SQL remains intentionally strict",
            "single Redis server, no failover or network partition guarantee",
        ],
    )
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
