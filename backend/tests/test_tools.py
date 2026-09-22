# =============================================================================
# QA Core 模块说明：backend/tests/test_tools.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import os
import tempfile
import unittest
from pathlib import Path

os.environ["RAG_PROVIDER"] = "local"

from app.document_store import DocumentStore
from app.tools import choose_tool, execute_tool
from tests.factories import synthetic_document


class ToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.store = DocumentStore(Path(self.temporary_directory.name))
        filename, content = synthetic_document()
        self.store.add(filename, content)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_question_about_uploaded_documents_selects_list_tool(self) -> None:
        self.assertEqual(choose_tool("我上传了哪些文档？"), ("list_documents", None))
        result = execute_tool("list_documents", self.store)
        self.assertIn("rag-guide.txt", result.answer)

    def test_search_tool_returns_matching_document_and_source(self) -> None:
        self.assertEqual(choose_tool("搜索 RAG"), ("search_documents", "rag"))
        result = execute_tool("search_documents", self.store, "RAG")
        self.assertIn("rag-guide.txt", result.answer)
        self.assertEqual(result.sources[0].source, "rag-guide.txt")
        self.assertTrue(all(source.score > 0 for source in result.sources))
