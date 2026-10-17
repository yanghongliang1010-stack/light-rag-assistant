# =============================================================================
# QA Core 模块说明：backend/tests/test_query_response_cache.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

from app.query_response_cache import QueryResponseCache


class QueryResponseCacheTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = [100.0]
        self.cache: QueryResponseCache[str] = QueryResponseCache(
            ttl_seconds=10,
            max_entries=2,
            wait_seconds=2,
            clock=lambda: self.now[0],
            secret=b"test-secret" * 4,
        )

    def request(self, question: str, compute, *, enabled: bool = True):  # noqa: ANN001
        return self.cache.get_or_compute(
            scope="owner-a",
            runtime_ref="supervisor:v1",
            version_ref="data:v1|knowledge:v1",
            question=question,
            enabled_for_request=enabled,
            compute=compute,
            cacheable=lambda value: value.startswith("ok:"),
        )

    def test_repeated_question_hits_but_never_exposes_question_in_snapshot(self) -> None:
        calls = [0]

        def compute() -> str:
            calls[0] += 1
            return "ok:answer"

        first = self.request("P1001 商品多少钱？", compute)
        second = self.request("P1001 商品多少钱？", compute)

        self.assertEqual((first.status, second.status), ("miss", "hit"))
        self.assertEqual(calls[0], 1)
        snapshot = self.cache.snapshot()
        self.assertEqual(snapshot["hits"], 1)
        self.assertEqual(snapshot["misses"], 1)
        self.assertNotIn("P1001", repr(snapshot))

    def test_versions_and_scopes_isolate_entries(self) -> None:
        calls = [0]

        def compute() -> str:
            calls[0] += 1
            return "ok:answer"

        self.request("P1001 商品多少钱？", compute)
        different_scope = self.cache.get_or_compute(
            scope="owner-b",
            runtime_ref="supervisor:v1",
            version_ref="data:v1|knowledge:v1",
            question="P1001 商品多少钱？",
            enabled_for_request=True,
            compute=compute,
            cacheable=lambda _: True,
        )
        different_version = self.cache.get_or_compute(
            scope="owner-a",
            runtime_ref="supervisor:v1",
            version_ref="data:v2|knowledge:v1",
            question="P1001 商品多少钱？",
            enabled_for_request=True,
            compute=compute,
            cacheable=lambda _: True,
        )

        self.assertEqual((different_scope.status, different_version.status), ("miss", "miss"))
        self.assertEqual(calls[0], 3)

    def test_expiry_and_lru_capacity_do_not_return_stale_results(self) -> None:
        values = iter(("ok:one", "ok:two", "ok:three", "ok:four", "ok:five"))

        def compute() -> str:
            return next(values)

        self.request("Q1", compute)
        self.request("Q2", compute)
        self.request("Q3", compute)
        self.assertEqual(self.cache.snapshot()["evictions"], 1)
        self.assertEqual(self.request("Q1", compute).status, "miss")
        self.now[0] += 11
        self.assertEqual(self.request("Q1", compute).status, "miss")
        self.assertGreaterEqual(self.cache.snapshot()["expired"], 1)

    def test_uncacheable_or_failed_results_do_not_create_negative_cache(self) -> None:
        calls = [0]

        def uncacheable() -> str:
            calls[0] += 1
            return "not-cacheable"

        self.assertEqual(self.request("实时库存", uncacheable).status, "bypassed")
        self.assertEqual(self.request("实时库存", uncacheable).status, "bypassed")
        self.assertEqual(calls[0], 2)

        def failing() -> str:
            raise RuntimeError("synthetic failure")

        with self.assertRaisesRegex(RuntimeError, "synthetic failure"):
            self.request("Q-failure", failing)
        self.assertEqual(self.request("Q-failure", lambda: "ok:recovered").status, "miss")

    def test_concurrent_identical_requests_are_singleflight_coalesced(self) -> None:
        calls = [0]
        call_lock = threading.Lock()
        barrier = threading.Barrier(32)

        def compute() -> str:
            with call_lock:
                calls[0] += 1
            time.sleep(0.05)
            return "ok:answer"

        def worker() -> str:
            barrier.wait(timeout=3)
            return self.request("P1001 商品多少钱？", compute).status

        with ThreadPoolExecutor(max_workers=32) as executor:
            statuses = list(executor.map(lambda _: worker(), range(32)))

        self.assertEqual(calls[0], 1)
        self.assertEqual(statuses.count("miss"), 1)
        self.assertEqual(statuses.count("coalesced"), 31)
        snapshot = self.cache.snapshot()
        self.assertEqual(snapshot["coalesced"], 31)
        self.assertEqual(snapshot["in_flight"], 0)

    def test_clearing_during_computation_does_not_repopulate_with_the_old_result(self) -> None:
        def compute() -> str:
            self.cache.clear()
            return "ok:old-definition"

        self.request("Q-release", compute)
        self.assertEqual(self.cache.snapshot()["entries"], 0)
        current = self.request("Q-release", lambda: "ok:new-definition")
        self.assertEqual(current.value, "ok:new-definition")
        self.assertEqual(current.status, "miss")

    def test_old_leader_cannot_replace_or_finish_a_new_generation(self) -> None:
        old_started, finish_old = threading.Event(), threading.Event()
        new_started, finish_new = threading.Event(), threading.Event()

        def old_compute() -> str:
            old_started.set()
            self.assertTrue(finish_old.wait(2))
            return "ok:old"

        def new_compute() -> str:
            new_started.set()
            self.assertTrue(finish_new.wait(2))
            return "ok:new"

        with ThreadPoolExecutor(max_workers=2) as executor:
            previous = executor.submit(self.request, "Q-release", old_compute)
            try:
                self.assertTrue(old_started.wait(2))
                self.cache.clear()
                current = executor.submit(self.request, "Q-release", new_compute)
                self.assertTrue(new_started.wait(1))
                finish_old.set()
                self.assertEqual(previous.result(timeout=2).value, "ok:old")
                self.assertEqual(self.cache.snapshot()["in_flight"], 1)
                finish_new.set()
                self.assertEqual(current.result(timeout=2).value, "ok:new")
            finally:
                finish_old.set()
                finish_new.set()
        self.assertEqual(self.request("Q-release", lambda: "ok:unused").value, "ok:new")

    def test_cacheability_exception_releases_the_inflight_slot(self) -> None:
        def invalid_policy(_: str) -> bool:
            raise ValueError("synthetic cacheability error")

        with self.assertRaisesRegex(ValueError, "synthetic cacheability error"):
            self.cache.get_or_compute(
                scope="owner-a",
                runtime_ref="v1",
                version_ref="v1",
                question="Q-policy",
                enabled_for_request=True,
                compute=lambda: "ok:answer",
                cacheable=invalid_policy,
            )
        self.assertEqual(self.cache.snapshot()["in_flight"], 0)


if __name__ == "__main__":
    unittest.main()
