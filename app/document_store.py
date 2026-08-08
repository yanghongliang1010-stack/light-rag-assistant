"""保存上传的 TXT 文档，并为问答接口提供检索器。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4

from app.retrieval import TfidfRetriever, split_text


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

    def add(self, filename: str, content: bytes) -> StoredDocument:
        safe_name = Path(filename).name
        if not safe_name.lower().endswith(".txt"):
            raise ValueError("第 3 阶段暂时只支持 .txt 文件")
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
        return document

    def list(self) -> list[StoredDocument]:
        return list(self.documents)

    def retriever(self) -> TfidfRetriever:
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
        return TfidfRetriever(all_chunks, sources=sources)

    def _load_index(self) -> list[StoredDocument]:
        if not self.index_path.exists():
            return []
        records = json.loads(self.index_path.read_text(encoding="utf-8"))
        return [StoredDocument(**record) for record in records]

    def _save_index(self) -> None:
        self.index_path.write_text(
            json.dumps([asdict(document) for document in self.documents], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
