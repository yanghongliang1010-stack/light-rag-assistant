# =============================================================================
# QA Core 模块说明：backend/tests/test_document_store.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import os
import tempfile
import unittest
from pathlib import Path

os.environ["RAG_PROVIDER"] = "local"

from app.document_store import MAX_DOCUMENT_BYTES, DocumentStore


class DocumentStoreTests(unittest.TestCase):
    def test_uploaded_document_is_listed_and_retrievable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = DocumentStore(Path(directory))
            document = store.add("guide.txt", "RAG 会先检索资料。\n然后给出回答。".encode("utf-8"))
            self.assertEqual(store.list(), [document])
            result = store.retriever().search("如何检索资料？", top_k=1)[0]
            self.assertEqual(result.source, "guide.txt")

    def test_non_txt_file_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "只支持"):
                DocumentStore(Path(directory)).add("guide.pdf", b"not a PDF parser yet")

    def test_oversized_document_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "不能超过 1 MiB"):
                DocumentStore(Path(directory)).add("guide.txt", b"a" * (MAX_DOCUMENT_BYTES + 1))

    def test_unsafe_filename_is_rejected_instead_of_being_sanitized(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "不能包含路径"):
                DocumentStore(Path(directory)).add("../guide.txt", b"safe content")
