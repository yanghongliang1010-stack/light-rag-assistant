# =============================================================================
# QA Core 模块说明：backend/app/knowledge_chunking.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""本地授权知识库的文本、父子与多模态描述切分合同。

这里的 ``image`` 块不是图像二进制的 OCR 或视觉推理结果；它只能保存已经
获得授权的图片说明和受控素材引用。这样媒体内容可以被本地检索，同时不会因
切分流程把原始图片发送给外部服务。
"""

from __future__ import annotations

import hashlib
import json
import re
from bisect import bisect_right
from dataclasses import asdict, dataclass

CONTENT_BLOCK_KINDS = frozenset({"text", "table", "image"})
PARENT_CHUNK_SIZE = 800
CHILD_CHUNK_SIZE = 160
CHILD_CHUNK_OVERLAP = 24
MIN_PARENT_CHUNK_SIZE = 200
MAX_PARENT_CHUNK_SIZE = 4_000
MIN_CHILD_CHUNK_SIZE = 80
MAX_CHILD_CHUNK_SIZE = 1_000
_ASSET_REFERENCE = re.compile(r"[\w.-]+(?::[\w.-]+)?\Z")
_SENTENCE_BOUNDARY = re.compile(r"[。！？!?][\"”’）)]*[ \t]*|(?<!\d)\.(?!\d)[ \t]*|\r\n|\r|\n")
_WORD_BOUNDARY = re.compile(r"\s+")


@dataclass(frozen=True)
class ChunkingConfig:
    """一个知识库版本的切分参数；不能由查询或文档正文隐式改变。"""

    parent_chunk_size: int = PARENT_CHUNK_SIZE
    child_chunk_size: int = CHILD_CHUNK_SIZE
    child_chunk_overlap: int = CHILD_CHUNK_OVERLAP


DEFAULT_CHUNKING_CONFIG = ChunkingConfig()


class KnowledgeChunkingError(ValueError):
    """内容块或切分参数不符合本地知识库合同。"""


@dataclass(frozen=True)
class KnowledgeContentBlock:
    """一个可追溯的知识内容块。

    ``text`` 是文本正文、已规范化的表格文本，或图片的人工/上游抽取说明；
    ``asset_ref`` 仅是私有素材的稳定引用，绝不写入本地路径、URL 或二进制。
    """

    kind: str
    text: str
    title: str | None = None
    asset_ref: str | None = None


@dataclass(frozen=True)
class ParentChunk:
    chunk_id: str
    document_version_id: str
    block_position: int
    parent_position: int
    content_kind: str
    text: str


@dataclass(frozen=True)
class ChildChunk:
    chunk_id: str
    parent_chunk_id: str
    document_version_id: str
    child_position: int
    content_kind: str
    text: str
    parent_text: str


def normalize_chunking_config(config: ChunkingConfig | None = None) -> ChunkingConfig:
    """校验可调范围，确保父块能容纳子块且重叠不会导致无限切分。"""
    candidate = config or DEFAULT_CHUNKING_CONFIG
    parent_size = candidate.parent_chunk_size
    child_size = candidate.child_chunk_size
    overlap = candidate.child_chunk_overlap
    if any(type(value) is not int for value in (parent_size, child_size, overlap)):
        raise KnowledgeChunkingError("CHUNKING_CONFIG_INVALID")
    if not MIN_PARENT_CHUNK_SIZE <= parent_size <= MAX_PARENT_CHUNK_SIZE:
        raise KnowledgeChunkingError("PARENT_CHUNK_SIZE_OUT_OF_RANGE")
    if not MIN_CHILD_CHUNK_SIZE <= child_size <= MAX_CHILD_CHUNK_SIZE:
        raise KnowledgeChunkingError("CHILD_CHUNK_SIZE_OUT_OF_RANGE")
    if child_size > parent_size:
        raise KnowledgeChunkingError("CHILD_CHUNK_EXCEEDS_PARENT")
    if not 0 <= overlap < child_size:
        raise KnowledgeChunkingError("CHILD_CHUNK_OVERLAP_INVALID")
    return ChunkingConfig(
        parent_chunk_size=parent_size,
        child_chunk_size=child_size,
        child_chunk_overlap=overlap,
    )


def serialize_chunking_config(config: ChunkingConfig | None = None) -> dict[str, int]:
    normalized = normalize_chunking_config(config)
    return {
        "parent_chunk_size": normalized.parent_chunk_size,
        "child_chunk_size": normalized.child_chunk_size,
        "child_chunk_overlap": normalized.child_chunk_overlap,
    }


def deserialize_chunking_config(value: object) -> ChunkingConfig:
    if value is None:
        return DEFAULT_CHUNKING_CONFIG
    if not isinstance(value, dict):
        raise KnowledgeChunkingError("CHUNKING_CONFIG_INVALID")
    values = [value.get(key) for key in serialize_chunking_config()]
    if any(type(item) is not int for item in values):
        raise KnowledgeChunkingError("CHUNKING_CONFIG_INVALID")
    return normalize_chunking_config(ChunkingConfig(*values))


def normalize_content_blocks(
    *, text: str = "", content_blocks: tuple[KnowledgeContentBlock, ...] = ()
) -> tuple[KnowledgeContentBlock, ...]:
    """将旧版纯文本与新版内容块收口为唯一可切分输入。"""
    if text.strip() and content_blocks:
        raise KnowledgeChunkingError("KNOWLEDGE_CONTENT_INPUT_AMBIGUOUS")
    if text.strip():
        return (KnowledgeContentBlock(kind="text", text=text.strip()),)
    if not content_blocks:
        raise KnowledgeChunkingError("KNOWLEDGE_CONTENT_REQUIRED")
    normalized: list[KnowledgeContentBlock] = []
    for block in content_blocks:
        if block.kind not in CONTENT_BLOCK_KINDS:
            raise KnowledgeChunkingError("KNOWLEDGE_CONTENT_BLOCK_KIND_INVALID")
        block_text = block.text.strip()
        if not block_text:
            raise KnowledgeChunkingError("KNOWLEDGE_CONTENT_BLOCK_TEXT_REQUIRED")
        title = block.title.strip() if block.title and block.title.strip() else None
        asset_ref = block.asset_ref.strip() if block.asset_ref and block.asset_ref.strip() else None
        if asset_ref is not None and (
            len(asset_ref) > 128
            or asset_ref in {".", ".."}
            or not _ASSET_REFERENCE.fullmatch(asset_ref)
            or (
                ":" in asset_ref
                and asset_ref.split(":", 1)[0].lower()
                in {"http", "https", "file", "data", "ftp", "mailto", "javascript", "blob"}
            )
        ):
            raise KnowledgeChunkingError("KNOWLEDGE_ASSET_REF_INVALID")
        if block.kind == "image" and not asset_ref:
            raise KnowledgeChunkingError("KNOWLEDGE_IMAGE_ASSET_REF_REQUIRED")
        normalized.append(
            KnowledgeContentBlock(
                kind=block.kind,
                text=block_text,
                title=title,
                asset_ref=asset_ref,
            )
        )
    return tuple(normalized)


def serialize_content_blocks(
    blocks: tuple[KnowledgeContentBlock, ...],
) -> list[dict[str, str | None]]:
    """生成可持久化的公开字段；不包含二进制、路径或外部地址。"""
    return [asdict(block) for block in blocks]


def deserialize_content_blocks(value: object) -> tuple[KnowledgeContentBlock, ...]:
    """从数据库 JSON 恢复并重新执行严格合同校验。"""
    if not isinstance(value, list):
        raise KnowledgeChunkingError("KNOWLEDGE_CONTENT_BLOCKS_INVALID")
    blocks: list[KnowledgeContentBlock] = []
    for item in value:
        if not isinstance(item, dict):
            raise KnowledgeChunkingError("KNOWLEDGE_CONTENT_BLOCKS_INVALID")
        kind = item.get("kind")
        text = item.get("text")
        title = item.get("title")
        asset_ref = item.get("asset_ref")
        if not isinstance(kind, str) or not isinstance(text, str):
            raise KnowledgeChunkingError("KNOWLEDGE_CONTENT_BLOCKS_INVALID")
        if title is not None and not isinstance(title, str):
            raise KnowledgeChunkingError("KNOWLEDGE_CONTENT_BLOCKS_INVALID")
        if asset_ref is not None and not isinstance(asset_ref, str):
            raise KnowledgeChunkingError("KNOWLEDGE_CONTENT_BLOCKS_INVALID")
        blocks.append(KnowledgeContentBlock(kind=kind, text=text, title=title, asset_ref=asset_ref))
    return normalize_content_blocks(content_blocks=tuple(blocks))


def content_fingerprint(blocks: tuple[KnowledgeContentBlock, ...]) -> str:
    """为发布版本生成稳定、包含模态类型的规范内容表示。"""
    return json.dumps(
        serialize_content_blocks(blocks), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def content_md5(blocks: tuple[KnowledgeContentBlock, ...]) -> str:
    """为本地资料去重生成 MD5 指纹，不作为安全或授权凭证。"""
    return hashlib.md5(  # noqa: S324 -- 用户指定的非安全内容去重指纹。
        content_fingerprint(blocks).encode("utf-8"), usedforsecurity=False
    ).hexdigest()


def render_content_text(blocks: tuple[KnowledgeContentBlock, ...]) -> str:
    """保留兼容旧字段的可读文本，不把素材引用暴露给检索答案。"""
    rendered: list[str] = []
    for block in blocks:
        prefix = ""
        if block.title:
            prefix += f"{block.title}\n"
        if block.kind == "image":
            prefix += "图片说明："
        elif block.kind == "table":
            prefix += "表格："
        rendered.append(prefix + block.text)
    return "\n\n".join(rendered)


def chunk_document(
    *,
    document_version_id: str,
    content_blocks: tuple[KnowledgeContentBlock, ...],
    chunking_config: ChunkingConfig | None = None,
) -> tuple[tuple[ParentChunk, ...], tuple[ChildChunk, ...]]:
    """生成稳定的父子块 ID；子块检索，父块作为回答上下文。"""
    if not document_version_id:
        raise KnowledgeChunkingError("DOCUMENT_VERSION_REQUIRED")
    config = normalize_chunking_config(chunking_config)
    blocks = normalize_content_blocks(content_blocks=content_blocks)
    parents: list[ParentChunk] = []
    children: list[ChildChunk] = []
    child_position = 1
    for block_position, block in enumerate(blocks, start=1):
        block_text = _display_block_text(block)
        for parent_position, parent_text in enumerate(
            _split_with_overlap(block_text, config.parent_chunk_size, overlap=0), start=1
        ):
            parent_id = f"{document_version_id}:b{block_position}:p{parent_position}"
            parent = ParentChunk(
                chunk_id=parent_id,
                document_version_id=document_version_id,
                block_position=block_position,
                parent_position=parent_position,
                content_kind=block.kind,
                text=parent_text,
            )
            parents.append(parent)
            for child_index, child_text in enumerate(
                _split_with_overlap(
                    parent_text,
                    config.child_chunk_size,
                    overlap=config.child_chunk_overlap,
                ),
                start=1,
            ):
                children.append(
                    ChildChunk(
                        chunk_id=f"{parent_id}:c{child_index}",
                        parent_chunk_id=parent_id,
                        document_version_id=document_version_id,
                        child_position=child_position,
                        content_kind=block.kind,
                        text=child_text,
                        parent_text=parent.text,
                    )
                )
                child_position += 1
    if not children:
        raise KnowledgeChunkingError("KNOWLEDGE_CONTENT_REQUIRED")
    return tuple(parents), tuple(children)


def _display_block_text(block: KnowledgeContentBlock) -> str:
    title = f"{block.title}\n" if block.title else ""
    prefix = {"text": "", "table": "表格：", "image": "图片说明："}[block.kind]
    return f"{title}{prefix}{block.text}".strip()


def _split_with_overlap(text: str, chunk_size: int, *, overlap: int) -> list[str]:
    if (
        type(chunk_size) is not int
        or type(overlap) is not int
        or chunk_size <= 0
        or overlap < 0
        or overlap >= chunk_size
    ):
        raise KnowledgeChunkingError("KNOWLEDGE_CHUNK_CONFIGURATION_INVALID")
    if not text.strip():
        return []
    # Slice the original characters rather than stripping and joining sentences. Internal
    # whitespace carries table rows, word boundaries and title/body separation.
    sentence_ends = [match.end() for match in _SENTENCE_BOUNDARY.finditer(text)]
    word_ends = [match.end() for match in _WORD_BOUNDARY.finditer(text)]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            for boundaries in (sentence_ends, word_ends):
                index = bisect_right(boundaries, end) - 1
                if index >= 0 and boundaries[index] > start + overlap:
                    end = boundaries[index]
                    break
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks
