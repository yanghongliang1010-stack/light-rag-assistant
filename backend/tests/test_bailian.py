# =============================================================================
# QA Core 模块说明：backend/tests/test_bailian.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import io
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from app.bailian import (
    BailianClient,
    BailianRequestError,
    BailianRetriever,
    build_retriever,
)
from app.settings import BailianRagSettings


def settings(*, retries: int = 0) -> BailianRagSettings:
    return BailianRagSettings(
        api_key="test-secret-key",
        embedding_url="https://llm-example.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/embeddings",
        rerank_url="https://llm-example.cn-beijing.maas.aliyuncs.com/compatible-api/v1/reranks",
        embedding_dimensions=2,
        max_retries=retries,
        candidate_k=20,
    )


class BailianClientTests(unittest.TestCase):
    def test_https_context_keeps_certificate_verification_enabled(self) -> None:
        client = BailianClient(settings())

        self.assertEqual(client.ssl_context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(client.ssl_context.check_hostname)

    def test_embedding_splits_batches_and_restores_index_order(self) -> None:
        client = BailianClient(settings())
        calls: list[list[str]] = []

        def fake_post(_url: str, body: dict[str, object]) -> dict[str, object]:
            batch = body["input"]
            assert isinstance(batch, list)
            calls.append(batch)
            return {
                "data": [
                    {"index": index, "embedding": [float(index), 1.0]}
                    for index in reversed(range(len(batch)))
                ]
            }

        with patch.object(client, "_post_json", side_effect=fake_post):
            vectors = client.embed_texts([f"text-{index}" for index in range(11)])

        self.assertEqual([len(batch) for batch in calls], [10, 1])
        self.assertEqual(vectors[0], [0.0, 1.0])
        self.assertEqual(vectors[9], [9.0, 1.0])
        self.assertEqual(vectors[10], [0.0, 1.0])

    def test_rerank_parses_index_and_score(self) -> None:
        client = BailianClient(settings())
        response = {
            "results": [
                {"index": 1, "relevance_score": 0.91},
                {"index": 0, "relevance_score": 0.22},
            ]
        }
        with patch.object(client, "_post_json", return_value=response):
            ranked = client.rerank("问题", ["片段一", "片段二"], top_n=2)
        self.assertEqual(ranked, [(1, 0.91), (0, 0.22)])

    def test_rerank_rejects_duplicate_or_invalid_indices(self) -> None:
        client = BailianClient(settings())
        response = {
            "results": [{"index": 0, "relevance_score": 0.8}, {"index": 0, "relevance_score": 0.7}]
        }
        with patch.object(client, "_post_json", return_value=response):
            with self.assertRaises(BailianRequestError) as context:
                client.rerank("问题", ["片段一"], top_n=1)
        self.assertEqual(context.exception.category, "invalid_response")

    def test_401_is_not_retried_and_error_does_not_expose_key(self) -> None:
        client = BailianClient(settings(retries=2))
        error = HTTPError(
            client.settings.embedding_url,
            401,
            "Unauthorized",
            hdrs=None,
            fp=io.BytesIO(b'{"message":"bad key"}'),
        )
        with patch("app.bailian.urlopen", side_effect=error) as request:
            with self.assertRaises(BailianRequestError) as context:
                client.embed_texts(["测试"])
        self.assertEqual(request.call_count, 1)
        self.assertIs(request.call_args.kwargs["context"], client.ssl_context)
        self.assertEqual(context.exception.category, "provider_error")
        self.assertNotIn("test-secret-key", str(context.exception))

    def test_500_is_retried_with_a_bounded_attempt_count(self) -> None:
        client = BailianClient(settings(retries=2))
        error = HTTPError(
            client.settings.embedding_url, 500, "Server Error", hdrs=None, fp=io.BytesIO(b"{}")
        )
        with (
            patch("app.bailian.urlopen", side_effect=error) as request,
            patch("app.bailian._retry_pause"),
        ):
            with self.assertRaises(BailianRequestError):
                client.embed_texts(["测试"])
        self.assertEqual(request.call_count, 3)

    def test_certificate_error_is_not_retried_or_bypassed(self) -> None:
        client = BailianClient(settings(retries=2))
        error = URLError(ssl.SSLCertVerificationError(1, "untrusted certificate"))

        with patch("app.bailian.urlopen", side_effect=error) as request:
            with self.assertRaises(BailianRequestError) as context:
                client.embed_texts(["测试"])

        self.assertEqual(request.call_count, 1)
        self.assertEqual(context.exception.category, "tls_error")
        self.assertTrue(client.ssl_context.check_hostname)
        self.assertEqual(client.ssl_context.verify_mode, ssl.CERT_REQUIRED)


class BailianRetrieverTests(unittest.TestCase):
    def test_embedding_and_rerank_success_exposes_actual_mode(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            retriever = BailianRetriever(
                ["退款需要人工审核。", "普通商品七天内可以退货。"],
                ["risk.txt", "return.txt"],
                settings(),
                Path(directory) / "vectors.json",
            )
            with (
                patch.object(
                    retriever.client,
                    "embed_texts",
                    side_effect=[[[1.0, 0.0], [0.0, 1.0]], [[0.0, 1.0]]],
                ),
                patch.object(retriever.client, "rerank", return_value=[(0, 0.95), (1, 0.2)]),
            ):
                outcome = retriever.retrieve("多久可以退货？", top_k=2)

        self.assertEqual(outcome.mode, "cloud_embedding_rerank")
        self.assertTrue(outcome.rerank_applied)
        self.assertEqual(outcome.results[0].source, "return.txt")
        self.assertEqual(outcome.results[0].score, 0.95)

    def test_rerank_failure_keeps_embedding_order(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            retriever = BailianRetriever(
                ["退款需要人工审核。", "普通商品七天内可以退货。"],
                ["risk.txt", "return.txt"],
                settings(),
                Path(directory) / "vectors.json",
            )
            with (
                patch.object(
                    retriever.client,
                    "embed_texts",
                    side_effect=[[[1.0, 0.0], [0.0, 1.0]], [[0.0, 1.0]]],
                ),
                patch.object(
                    retriever.client, "rerank", side_effect=BailianRequestError("timeout")
                ),
            ):
                outcome = retriever.retrieve("多久可以退货？", top_k=1)

        self.assertEqual(outcome.mode, "cloud_embedding")
        self.assertFalse(outcome.rerank_applied)
        self.assertEqual(outcome.degraded_reason, "timeout")
        self.assertEqual(outcome.results[0].source, "return.txt")

    def test_embedding_failure_falls_back_to_tfidf(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            retriever = BailianRetriever(
                ["退款需要人工审核。", "普通商品七天内可以退货。"],
                ["risk.txt", "return.txt"],
                settings(),
                Path(directory) / "vectors.json",
            )
            with patch.object(
                retriever.client, "embed_texts", side_effect=BailianRequestError("network_error")
            ):
                outcome = retriever.retrieve("七天退货", top_k=1)

        self.assertEqual(outcome.mode, "tfidf_fallback")
        self.assertEqual(outcome.degraded_reason, "network_error")
        self.assertEqual(outcome.results[0].source, "return.txt")

    def test_disk_cache_avoids_embedding_documents_again_after_restart(self) -> None:
        chunks = ["退款需要人工审核。", "普通商品七天内可以退货。"]
        sources = ["risk.txt", "return.txt"]
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / "vectors.json"
            first = BailianRetriever(chunks, sources, settings(), cache_path)
            with (
                patch.object(
                    first.client,
                    "embed_texts",
                    side_effect=[[[1.0, 0.0], [0.0, 1.0]], [[0.0, 1.0]]],
                ) as first_embed,
                patch.object(first.client, "rerank", return_value=[(0, 0.9)]),
            ):
                first.retrieve("退货时间", top_k=1)

            second = BailianRetriever(chunks, sources, settings(), cache_path)
            with (
                patch.object(
                    second.client, "embed_texts", return_value=[[0.0, 1.0]]
                ) as second_embed,
                patch.object(second.client, "rerank", return_value=[(0, 0.9)]),
            ):
                second.retrieve("退货期限", top_k=1)

        self.assertEqual(first_embed.call_count, 2)
        second_embed.assert_called_once_with(["退货期限"])

    def test_prepare_index_separates_document_embedding_from_query(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            retriever = BailianRetriever(
                ["退款需要人工审核。", "普通商品七天内可以退货。"],
                ["risk.txt", "return.txt"],
                settings(),
                Path(directory) / "vectors.json",
            )
            with patch.object(
                retriever.client,
                "embed_texts",
                return_value=[[1.0, 0.0], [0.0, 1.0]],
            ) as embed:
                count = retriever.prepare_index()

        self.assertEqual(count, 2)
        embed.assert_called_once_with(["退款需要人工审核。", "普通商品七天内可以退货。"])

    def test_build_without_cloud_settings_never_creates_cloud_client(self) -> None:
        with patch("app.bailian.get_bailian_rag_settings", return_value=None):
            retriever = build_retriever(["本地资料。"], ["local.txt"], Path("unused.json"))
        outcome = retriever.retrieve("资料", top_k=1)
        self.assertEqual(outcome.mode, "tfidf_local")


if __name__ == "__main__":
    unittest.main()
