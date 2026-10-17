# =============================================================================
# QA Core 模块说明：backend/tests/test_retrieval.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import unittest

from app.retrieval import TfidfRetriever, split_text


class RetrievalTests(unittest.TestCase):
    def test_split_text_returns_multiple_chunks(self) -> None:
        chunks = split_text("第一句介绍检索。第二句介绍向量。第三句介绍来源。", chunk_size=12)
        self.assertGreaterEqual(len(chunks), 2)

    def test_split_text_hard_splits_long_text_without_punctuation(self) -> None:
        chunks = split_text("检" * 25, chunk_size=10)
        self.assertEqual([len(chunk) for chunk in chunks], [10, 10, 5])

    def test_search_returns_at_most_top_k_and_excludes_zero_score_results(self) -> None:
        retriever = TfidfRetriever(
            ["苹果适合做派。", "向量检索会找相关资料。", "FastAPI 可以做接口。"]
        )
        results = retriever.search("如何检索资料？", top_k=2)
        self.assertEqual(len(results), 1)
        self.assertTrue(all(result.score > 0 for result in results))
        self.assertIn("检索", results[0].text)


if __name__ == "__main__":
    unittest.main()
