# =============================================================================
# QA Core 模块说明：backend/app/document_store.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""保存上传的 TXT 文档，并为问答接口提供检索器。"""

from __future__ import annotations

import json
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4

from app.bailian import build_retriever
from app.retrieval import Retriever, split_text

MAX_DOCUMENT_BYTES = 1_048_576
MAX_DOCUMENT_FILENAME_LENGTH = 128


@dataclass(frozen=True)
class StoredDocument:
    id: str
    filename: str
    chunk_count: int


class DocumentStore:
    """小型本地文档库。当前阶段仅允许 UTF-8 编码的 TXT 文件。"""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.upload_dir = data_dir / "uploads"
        self.index_path = data_dir / "documents.json"
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.documents = self._load_index()
        self._retriever_cache: Retriever | None = None

    def add(self, filename: str, content: bytes) -> StoredDocument:
        safe_name = validate_document_filename(filename)
        if len(content) > MAX_DOCUMENT_BYTES:
            raise ValueError("文件不能超过 1 MiB")
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError("请上传 UTF-8 编码的 TXT 文件") from error
        chunks = split_text(text)
        if not chunks:
            raise ValueError("文件没有可检索的文字")

        document = StoredDocument(id=uuid4().hex, filename=safe_name, chunk_count=len(chunks))
        (self.upload_dir / f"{document.id}.txt").write_text(text, encoding="utf-8")
        self.documents.append(document)
        self._save_index()
        self._retriever_cache = None
        return document

    def list(self) -> list[StoredDocument]:
        return list(self.documents)

    def retriever(self) -> Retriever:
        if self._retriever_cache is not None:
            return self._retriever_cache
        all_chunks: list[str] = []
        sources: list[str] = []
        for document in self.documents:
            path = self.upload_dir / f"{document.id}.txt"
            if not path.exists():
                continue
            chunks = split_text(path.read_text(encoding="utf-8"))
            all_chunks.extend(chunks)
            sources.extend([document.filename] * len(chunks))
        if not all_chunks:
            raise ValueError("还没有已上传的文档，请先调用 POST /documents")
        self._retriever_cache = build_retriever(
            all_chunks,
            sources,
            cache_path=self.data_dir / ".cache" / "bailian_embeddings.json",
        )
        return self._retriever_cache

    def _load_index(self) -> list[StoredDocument]:
        if not self.index_path.exists():
            return []
        records = json.loads(self.index_path.read_text(encoding="utf-8"))
        return [StoredDocument(**record) for record in records]

    def _save_index(self) -> None:
        self.index_path.write_text(
            json.dumps(
                [asdict(document) for document in self.documents], ensure_ascii=False, indent=2
            ),
            encoding="utf-8",
        )


def validate_document_filename(filename: str) -> str:
    """仅允许安全、可展示的 TXT 文件名；不接受或静默修正路径。"""
    normalized = unicodedata.normalize("NFC", filename)
    if not normalized:
        raise ValueError("文件名不能为空")
    if len(normalized) > MAX_DOCUMENT_FILENAME_LENGTH:
        raise ValueError("文件名不能超过 128 个字符")
    if normalized != Path(normalized).name or "/" in normalized or "\\" in normalized:
        raise ValueError("文件名不能包含路径")
    if normalized.startswith("."):
        raise ValueError("文件名不能以 . 开头")
    if any(unicodedata.category(character).startswith("C") for character in normalized):
        raise ValueError("文件名不能包含控制字符")
    if Path(normalized).suffix.lower() != ".txt":
        raise ValueError("当前演示版只支持 .txt 文件")
    return normalized
