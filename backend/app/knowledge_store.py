# =============================================================================
# QA Core 模块说明：backend/app/knowledge_store.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""授权知识库的持久化发布与查询时装载。"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Callable, Mapping, Protocol
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.engine import Engine

from app.authorized_rag import (
    AuthorizedDocument,
    AuthorizedRagError,
    AuthorizedRagResult,
    AuthorizedRagService,
    IndexedChildChunk,
    PublishedKnowledgeBase,
)
from app.import_models import (
    knowledge_base_member,
    knowledge_base_version,
    knowledge_child_chunk,
    knowledge_document,
    knowledge_document_version,
    knowledge_parent_chunk,
    knowledge_vector_index,
)
from app.knowledge_chunking import (
    DEFAULT_CHUNKING_CONFIG,
    ChildChunk,
    ChunkingConfig,
    KnowledgeChunkingError,
    KnowledgeContentBlock,
    chunk_document,
    content_fingerprint,
    content_md5,
    deserialize_chunking_config,
    deserialize_content_blocks,
    normalize_content_blocks,
    render_content_text,
    serialize_chunking_config,
    serialize_content_blocks,
)
from app.query_response_cache import QueryResponseCache, invalidate_cache_namespace
from app.retrieval import (
    SparseTfidfIndex,
    build_sparse_tfidf_index,
    vectorize_sparse_tfidf,
)
from app.runtime_reliability import create_runtime_engine
from app.settings import load_dotenv

RETRIEVAL_CONTRACT_VERSION = "retrieval-local-sparse-tfidf-vector-parent-child-v4"
LEGACY_VECTOR_CONTRACT = "retrieval-local-sparse-tfidf-vector-parent-child-v3"
_VERSION_KEY_PATTERN = re.compile(r"[a-z0-9][a-z0-9._-]{2,127}")
_DOCUMENT_KINDS = {"PRODUCT_MATERIAL", "POLICY", "FAQ", "SOP", "METRIC_DEFINITION"}


class KnowledgeStoreError(ValueError):
    """知识文档的授权、版本或发布合同不满足。"""


@dataclass(frozen=True)
class KnowledgeDocumentInput:
    source_name: str
    document_kind: str
    authorization_scope_ref: str
    text: str = ""
    content_blocks: tuple[KnowledgeContentBlock, ...] = ()
    effective_until: datetime | None = None
    external_processing_allowed: bool = False


@dataclass(frozen=True)
class KnowledgeBasePublication:
    knowledge_base_version_id: str
    version_key: str
    document_count: int
    index_manifest_sha256: str
    chunking_config: ChunkingConfig = DEFAULT_CHUNKING_CONFIG
    cache_cleanup_state: str = "completed"


@dataclass(frozen=True)
class KnowledgeDocumentSummary:
    """知识库管理页的安全资料摘要，不携带正文或内容指纹。"""

    source_name: str
    document_kind: str
    authorization_scope_ref: str
    document_version_id: str = ""
    reusable: bool = True


@dataclass(frozen=True)
class KnowledgeBaseVersionSummary:
    """用于版本查看的受控元数据。"""

    knowledge_base_version_id: str
    version_key: str
    visibility_state: str
    published_at: datetime | None
    retired_at: datetime | None
    documents: tuple[KnowledgeDocumentSummary, ...]
    chunking_config: ChunkingConfig = DEFAULT_CHUNKING_CONFIG


@dataclass(frozen=True)
class _PreparedKnowledgeDocument:
    """已规范化、可安全计算内容指纹的发布资料。"""

    item: KnowledgeDocumentInput
    content_blocks: tuple[KnowledgeContentBlock, ...]
    rendered_text: str
    content_sha256: str
    content_md5: str


class RagSearchService(Protocol):
    def search(self, question: str, *, top_k: int = 3) -> AuthorizedRagResult: ...


class KnowledgeBasePublisher:
    """将已确认授权和有效期的文档集合原子发布为一个知识库版本。"""

    def __init__(
        self, engine: Engine, *, cache_invalidator: Callable[[], None] | None = None
    ) -> None:
        self.engine = engine
        self.cache_invalidator = cache_invalidator or (lambda: invalidate_knowledge_caches(engine))

    def publish(
        self,
        *,
        version_key: str,
        documents: tuple[KnowledgeDocumentInput, ...],
        base_version_id: str | None = None,
        retained_document_version_ids: tuple[str, ...] = (),
        chunking_config: ChunkingConfig = DEFAULT_CHUNKING_CONFIG,
        now: datetime | None = None,
    ) -> KnowledgeBasePublication:
        published_at = now or datetime.now(UTC)
        if documents:
            _validate_publication_input(version_key, documents, published_at)
        elif not retained_document_version_ids or not _VERSION_KEY_PATTERN.fullmatch(version_key):
            raise KnowledgeStoreError("MISSING_AUTHORIZED_DOCUMENTS")
        if retained_document_version_ids and not base_version_id:
            raise KnowledgeStoreError("KNOWLEDGE_BASE_REFERENCE_REQUIRED")
        if len(set(retained_document_version_ids)) != len(retained_document_version_ids):
            raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_REFERENCE_DUPLICATED")
        prepared_documents = _prepare_documents(documents)
        if _duplicated_content_source_names(prepared_documents):
            raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_CONTENT_DUPLICATED")
        try:
            normalized_chunking_config = deserialize_chunking_config(
                serialize_chunking_config(chunking_config)
            )
        except KnowledgeChunkingError as error:
            raise KnowledgeStoreError(str(error)) from error
        document_versions: list[dict[str, object]] = []
        with self.engine.begin() as connection:
            if base_version_id:
                current = connection.execute(
                    select(knowledge_base_version.c.knowledge_base_version_id)
                    .where(
                        knowledge_base_version.c.knowledge_base_version_id == base_version_id,
                        knowledge_base_version.c.visibility_state == "published",
                        knowledge_base_version.c.retired_at.is_(None),
                    )
                    .with_for_update()
                ).scalar_one_or_none()
                if current is None:
                    raise KnowledgeStoreError("KNOWLEDGE_BASE_CHANGED")
                selected = _retained_documents(
                    connection, base_version_id, retained_document_version_ids, published_at
                )
                document_versions.extend(selected)
                names = [item["source_name"] for item in selected] + [
                    item.source_name for item in documents
                ]
                if len(names) != len(set(names)):
                    raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_SOURCE_DUPLICATED")
            if not 1 <= len(document_versions) + len(documents) <= 20:
                raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_COUNT_INVALID")
            existing_version = connection.execute(
                select(knowledge_base_version.c.knowledge_base_version_id).where(
                    knowledge_base_version.c.version_key == version_key
                )
            ).scalar_one_or_none()
            if existing_version is not None:
                raise KnowledgeStoreError("KNOWLEDGE_BASE_VERSION_KEY_EXISTS")

            if _stored_content_md5s(connection, prepared_documents):
                raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_CONTENT_DUPLICATED")

            for prepared in prepared_documents:
                item = prepared.item
                document_id = connection.execute(
                    select(knowledge_document.c.knowledge_document_id).where(
                        knowledge_document.c.source_name == item.source_name
                    )
                ).scalar_one_or_none()
                if document_id is None:
                    document_id = str(uuid4())
                    connection.execute(
                        knowledge_document.insert().values(
                            knowledge_document_id=document_id,
                            source_name=item.source_name,
                            document_kind=item.document_kind,
                            created_at=published_at,
                            retired_at=None,
                        )
                    )
                document_version_id = connection.execute(
                    select(knowledge_document_version.c.document_version_id).where(
                        knowledge_document_version.c.knowledge_document_id == document_id,
                        knowledge_document_version.c.content_sha256 == prepared.content_sha256,
                    )
                ).scalar_one_or_none()
                if document_version_id is None:
                    document_version_id = str(uuid4())
                    connection.execute(
                        knowledge_document_version.insert().values(
                            document_version_id=document_version_id,
                            knowledge_document_id=document_id,
                            content_text=prepared.rendered_text,
                            content_blocks_json=serialize_content_blocks(prepared.content_blocks),
                            content_sha256=prepared.content_sha256,
                            content_md5=prepared.content_md5,
                            authorization_scope_ref=item.authorization_scope_ref,
                            authorization_state="authorized",
                            effective_from=published_at,
                            effective_until=item.effective_until,
                            external_processing_allowed=item.external_processing_allowed,
                            created_at=published_at,
                            retired_at=None,
                        )
                    )
                document_versions.append(
                    {
                        "document_version_id": str(document_version_id),
                        "sha256": prepared.content_sha256,
                        "content_blocks": prepared.content_blocks,
                    }
                )

            manifest = _manifest_sha256(document_versions)
            knowledge_base_version_id = str(uuid4())
            connection.execute(
                knowledge_base_version.insert().values(
                    knowledge_base_version_id=knowledge_base_version_id,
                    version_key=version_key,
                    retrieval_contract_version=RETRIEVAL_CONTRACT_VERSION,
                    index_manifest_sha256=manifest,
                    chunking_config_json=serialize_chunking_config(normalized_chunking_config),
                    visibility_state="candidate",
                    created_at=published_at,
                    published_at=None,
                    retired_at=None,
                )
            )
            connection.execute(
                knowledge_base_member.insert(),
                [
                    {
                        "knowledge_base_version_id": knowledge_base_version_id,
                        "document_version_id": item["document_version_id"],
                        "member_position": position,
                    }
                    for position, item in enumerate(document_versions, start=1)
                ],
            )
            _persist_knowledge_vector_index(
                connection,
                knowledge_base_version_id=knowledge_base_version_id,
                document_versions=document_versions,
                chunking_config=normalized_chunking_config,
            )
            connection.execute(
                update(knowledge_base_version)
                .where(
                    knowledge_base_version.c.visibility_state == "published",
                    knowledge_base_version.c.retired_at.is_(None),
                )
                .values(retired_at=published_at)
            )
            transitioned = connection.execute(
                update(knowledge_base_version)
                .where(
                    knowledge_base_version.c.knowledge_base_version_id == knowledge_base_version_id,
                    knowledge_base_version.c.visibility_state == "candidate",
                )
                .values(visibility_state="published", published_at=published_at)
            )
            if transitioned.rowcount != 1:
                raise KnowledgeStoreError("KNOWLEDGE_BASE_PUBLISH_TRANSITION_FAILED")
            # 事务尚未提交：若本地检索无法构建，候选、退役与发布切换会一起回滚。
            AuthorizedRagService(
                _load_knowledge_base(connection, knowledge_base_version_id, published_at)
            )
        # engine.begin 已成功提交；清缓存失败不能回滚已经发布的事实。
        cache_cleanup_state = "completed"
        try:
            self.cache_invalidator()
        except Exception:
            cache_cleanup_state = "best_effort_failed"
        return KnowledgeBasePublication(
            knowledge_base_version_id=knowledge_base_version_id,
            version_key=version_key,
            document_count=len(document_versions),
            index_manifest_sha256=manifest,
            chunking_config=normalized_chunking_config,
            cache_cleanup_state=cache_cleanup_state,
        )

    def retry_cache_cleanup(self) -> None:
        """幂等重试缓存维护，不改变已提交的知识版本。"""
        self.cache_invalidator()

    def find_duplicate_document_source_names(
        self,
        *,
        documents: tuple[KnowledgeDocumentInput, ...],
        now: datetime | None = None,
    ) -> tuple[str, ...]:
        """只检查资料内容是否已存在，不持久化正文、指纹或候选版本。"""
        _validate_document_inputs(documents, now or datetime.now(UTC))
        prepared_documents = _prepare_documents(documents)
        duplicate_names = set(_duplicated_content_source_names(prepared_documents))
        with self.engine.connect() as connection:
            stored_md5s = _stored_content_md5s(connection, prepared_documents)
        duplicate_names.update(
            prepared.item.source_name
            for prepared in prepared_documents
            if prepared.content_md5 in stored_md5s
        )
        return tuple(
            prepared.item.source_name
            for prepared in prepared_documents
            if prepared.item.source_name in duplicate_names
        )

    def list_versions(
        self, *, limit: int = 20, offset: int = 0, query: str = "", current_only: bool = False
    ) -> tuple[KnowledgeBaseVersionSummary, ...]:
        """返回可管理的版本与资料登记摘要，不读取或返回资料正文。"""
        if not 1 <= limit <= 50:
            raise KnowledgeStoreError("KNOWLEDGE_BASE_LIST_LIMIT_INVALID")
        if type(offset) is not int or not 0 <= offset <= 100_000 or len(query) > 128:
            raise KnowledgeStoreError("KNOWLEDGE_BASE_LIST_LIMIT_INVALID")
        with self.engine.connect() as connection:
            bases = connection.execute(
                select(
                    knowledge_base_version.c.knowledge_base_version_id,
                    knowledge_base_version.c.version_key,
                    knowledge_base_version.c.visibility_state,
                    knowledge_base_version.c.published_at,
                    knowledge_base_version.c.retired_at,
                    knowledge_base_version.c.chunking_config_json,
                )
                .where(knowledge_base_version.c.version_key.contains(query, autoescape=True))
                .where(
                    (
                        knowledge_base_version.c.retired_at.is_(None)
                        & (knowledge_base_version.c.visibility_state == "published")
                    )
                    if current_only
                    else True
                )
                .order_by(
                    knowledge_base_version.c.created_at.desc(),
                    knowledge_base_version.c.knowledge_base_version_id.desc(),
                )
                .limit(limit)
                .offset(offset)
            ).mappings()
            return tuple(
                KnowledgeBaseVersionSummary(
                    knowledge_base_version_id=str(base["knowledge_base_version_id"]),
                    version_key=str(base["version_key"]),
                    visibility_state=str(base["visibility_state"]),
                    published_at=_as_utc(base["published_at"])
                    if base["published_at"] is not None
                    else None,
                    retired_at=_as_utc(base["retired_at"])
                    if base["retired_at"] is not None
                    else None,
                    chunking_config=deserialize_chunking_config(base["chunking_config_json"]),
                    documents=tuple(
                        KnowledgeDocumentSummary(
                            source_name=str(document["source_name"]),
                            document_kind=str(document["document_kind"]),
                            authorization_scope_ref=str(document["authorization_scope_ref"]),
                            document_version_id=str(document["document_version_id"]),
                            reusable=(
                                document["authorization_state"] == "authorized"
                                and document["retired_at"] is None
                                and document["document_retired_at"] is None
                                and _as_utc(document["effective_from"]) <= datetime.now(UTC)
                                and (
                                    document["effective_until"] is None
                                    or _as_utc(document["effective_until"]) >= datetime.now(UTC)
                                )
                            ),
                        )
                        for document in connection.execute(
                            select(
                                knowledge_document_version.c.document_version_id,
                                knowledge_document_version.c.authorization_state,
                                knowledge_document_version.c.effective_from,
                                knowledge_document_version.c.effective_until,
                                knowledge_document_version.c.retired_at,
                                knowledge_document.c.retired_at.label("document_retired_at"),
                                knowledge_document.c.source_name,
                                knowledge_document.c.document_kind,
                                knowledge_document_version.c.authorization_scope_ref,
                            )
                            .select_from(
                                knowledge_base_member.join(
                                    knowledge_document_version,
                                    knowledge_base_member.c.document_version_id
                                    == knowledge_document_version.c.document_version_id,
                                ).join(
                                    knowledge_document,
                                    knowledge_document_version.c.knowledge_document_id
                                    == knowledge_document.c.knowledge_document_id,
                                )
                            )
                            .where(
                                knowledge_base_member.c.knowledge_base_version_id
                                == base["knowledge_base_version_id"]
                            )
                            .order_by(knowledge_base_member.c.member_position)
                        ).mappings()
                    ),
                )
                for base in bases
            )


def _retained_documents(connection, base_id, references, now):
    if not references:
        return []
    versions = knowledge_document_version
    query = (
        select(
            versions.c.document_version_id,
            versions.c.authorization_state,
            versions.c.effective_from,
            versions.c.effective_until,
            versions.c.retired_at,
            knowledge_document.c.retired_at.label("document_retired_at"),
            knowledge_document.c.source_name,
        )
        .select_from(
            knowledge_base_member.join(
                versions,
                knowledge_base_member.c.document_version_id == versions.c.document_version_id,
            ).join(
                knowledge_document,
                versions.c.knowledge_document_id == knowledge_document.c.knowledge_document_id,
            )
        )
        .where(
            knowledge_base_member.c.knowledge_base_version_id == base_id,
            versions.c.document_version_id.in_(references),
        )
        .with_for_update(of=versions)
    )
    metadata = {row["document_version_id"]: row for row in connection.execute(query).mappings()}
    for reference in references:
        row = metadata.get(reference)
        if (
            row is None
            or row["authorization_state"] != "authorized"
            or row["retired_at"] is not None
            or row["document_retired_at"] is not None
            or _as_utc(row["effective_from"]) > now
            or (row["effective_until"] is not None and _as_utc(row["effective_until"]) < now)
        ):
            raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_REFERENCE_UNAVAILABLE")
    rows = {
        row["document_version_id"]: row
        for row in connection.execute(
            select(
                versions.c.document_version_id,
                versions.c.content_text,
                versions.c.content_sha256,
                versions.c.content_blocks_json,
            ).where(versions.c.document_version_id.in_(references))
        ).mappings()
    }
    return [
        {
            "document_version_id": reference,
            "source_name": metadata[reference]["source_name"],
            "sha256": rows[reference]["content_sha256"],
            "content_blocks": deserialize_content_blocks(rows[reference]["content_blocks_json"])
            if rows[reference]["content_blocks_json"] is not None
            else normalize_content_blocks(text=rows[reference]["content_text"]),
        }
        for reference in references
    ]


def _persist_knowledge_vector_index(
    connection,
    *,
    knowledge_base_version_id: str,
    document_versions: list[dict[str, object]],
    chunking_config: ChunkingConfig,
) -> None:
    """在发布事务内完成切块、稀疏向量化和持久化，查询阶段不再重切正文。"""
    parents = []
    children = []
    for document in document_versions:
        document_version_id = document["document_version_id"]
        content_blocks = document["content_blocks"]
        if not isinstance(document_version_id, str) or not isinstance(content_blocks, tuple):
            raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_VERSION_INVALID")
        try:
            document_parents, document_children = chunk_document(
                document_version_id=document_version_id,
                content_blocks=content_blocks,
                chunking_config=chunking_config,
            )
        except KnowledgeChunkingError as error:
            raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_VERSION_INVALID") from error
        parents.extend(document_parents)
        children.extend(document_children)
    if not parents or not children:
        raise KnowledgeStoreError("KNOWLEDGE_CHUNKING_RESULT_EMPTY")

    index = build_sparse_tfidf_index([child.text for child in children])
    connection.execute(
        knowledge_parent_chunk.insert(),
        [
            {
                "knowledge_base_version_id": knowledge_base_version_id,
                "parent_chunk_id": parent.chunk_id,
                "document_version_id": parent.document_version_id,
                "block_position": parent.block_position,
                "parent_position": parent.parent_position,
                "content_kind": parent.content_kind,
                "content_text": parent.text,
            }
            for parent in parents
        ],
    )
    connection.execute(
        knowledge_child_chunk.insert(),
        [
            {
                "knowledge_base_version_id": knowledge_base_version_id,
                "child_chunk_id": child.chunk_id,
                "parent_chunk_id": child.parent_chunk_id,
                "document_version_id": child.document_version_id,
                "child_position": child.child_position,
                "content_kind": child.content_kind,
                "content_text": child.text,
                "vector_json": vectorize_sparse_tfidf(child.text, index),
            }
            for child in children
        ],
    )
    connection.execute(
        knowledge_vector_index.insert().values(
            knowledge_base_version_id=knowledge_base_version_id,
            vectorizer_contract_version=RETRIEVAL_CONTRACT_VERSION,
            document_count=index.document_count,
            document_frequency_json=index.document_frequency,
        )
    )


class DatabaseAuthorizedRagService:
    """小型权限／版本读取保持严格，正文和向量按不可变版本缓存。"""

    def __init__(self, engine: Engine, *, now: Callable[[], datetime] | None = None) -> None:
        self.engine = engine
        self._now = now or (lambda: datetime.now(UTC))
        namespace = _knowledge_cache_namespace(engine)
        self._metadata_cache = QueryResponseCache.from_environment(
            namespace=namespace + ":metadata",
            ttl_seconds=2,
            stale_seconds=0,
        )
        self._snapshot_cache = QueryResponseCache.from_environment(
            namespace=namespace + ":snapshot",
            ttl_seconds=300,
            stale_seconds=60,
            serializer=_serialize_snapshot,
            deserializer=_deserialize_snapshot,
            copy_values=False,
        )
        self._compiled_cache = QueryResponseCache.from_environment(
            backend=None,
            namespace=namespace + ":compiled",
            ttl_seconds=300,
            max_entries=8,
            copy_values=False,
            serializer=lambda service: _serialize_snapshot(service.knowledge_base),
        )

    def _read_descriptor(self):
        current_time = self._now()
        with self.engine.connect() as connection:
            knowledge_base_id = connection.execute(
                select(knowledge_base_version.c.knowledge_base_version_id).where(
                    knowledge_base_version.c.visibility_state == "published",
                    knowledge_base_version.c.retired_at.is_(None),
                )
            ).scalar_one_or_none()
            if knowledge_base_id is None:
                return None
            controls = list(
                connection.execute(
                    select(
                        knowledge_document_version.c.document_version_id,
                        knowledge_document_version.c.authorization_state,
                        knowledge_document_version.c.effective_from,
                        knowledge_document_version.c.effective_until,
                        knowledge_document_version.c.retired_at,
                    )
                    .select_from(
                        knowledge_base_member.join(
                            knowledge_document_version,
                            knowledge_base_member.c.document_version_id
                            == knowledge_document_version.c.document_version_id,
                        )
                    )
                    .where(knowledge_base_member.c.knowledge_base_version_id == knowledge_base_id)
                    .order_by(knowledge_base_member.c.member_position)
                ).mappings()
            )
        # 不缓存授权决策；撤销或到期会立刻得到新指纹，不能复用旧快照。
        permissions = [
            [
                str(row["document_version_id"]),
                row["authorization_state"],
                str(row["effective_from"]),
                str(row["effective_until"]),
                str(row["retired_at"]),
                _as_utc(row["effective_from"]) <= current_time,
                row["effective_until"] is None or _as_utc(row["effective_until"]) >= current_time,
            ]
            for row in controls
        ]
        revision = hashlib.sha256(
            json.dumps([str(knowledge_base_id), permissions]).encode()
        ).hexdigest()
        allowed = bool(controls) and all(
            row["authorization_state"] == "authorized"
            and row["retired_at"] is None
            and _as_utc(row["effective_from"]) <= current_time
            and (row["effective_until"] is None or _as_utc(row["effective_until"]) >= current_time)
            for row in controls
        )
        return {"id": str(knowledge_base_id), "revision": revision, "allowed": allowed}

    def _descriptor(self):
        arguments = dict(
            scope="workspace",
            runtime_ref=RETRIEVAL_CONTRACT_VERSION,
            version_ref="published-pointer",
            question="current-authorized-version",
            compute=self._read_descriptor,
            # 有版本时始终核验权限；仅确定没有已发布版本时缓存空值。
            cacheable=lambda value: value is None,
        )
        resolution = self._metadata_cache.get_or_compute(enabled_for_request=True, **arguments)
        if resolution.status == "coalesced" and resolution.value is not None:
            # 权限读取合并可能跨过撤销提交点；等待者必须在自己的请求内重新核验。
            return self._metadata_cache.get_or_compute(enabled_for_request=False, **arguments).value
        return resolution.value

    def cache_revision(self) -> str:
        descriptor = self._descriptor()
        return descriptor["revision"] if descriptor else "none"

    def search(self, question: str, *, top_k: int = 3) -> AuthorizedRagResult:
        descriptor = self._descriptor()
        if descriptor is None or not descriptor.get("allowed", True):
            raise AuthorizedRagError("MISSING_AUTHORIZED_DOCUMENTS")

        def load():
            with self.engine.connect() as connection:
                snapshot = _load_knowledge_base(connection, descriptor["id"], self._now())
            AuthorizedRagService(snapshot)
            return snapshot

        def compile_search():
            # 先命中本机检索索引；共享载荷超过上限时也不应每次重新装载数据库。
            snapshot = self._snapshot_cache.get_or_compute(
                scope="workspace",
                runtime_ref=RETRIEVAL_CONTRACT_VERSION,
                version_ref=descriptor["revision"],
                question="compiled-authorized-snapshot",
                enabled_for_request=True,
                compute=load,
                cacheable=lambda _: True,
                allow_stale=True,
            ).value
            return AuthorizedRagService(snapshot)

        compiled = self._compiled_cache.get_or_compute(
            scope="workspace",
            runtime_ref=RETRIEVAL_CONTRACT_VERSION,
            version_ref=descriptor["revision"],
            question="compiled-search-index",
            enabled_for_request=True,
            compute=compile_search,
            cacheable=lambda _: True,
            allow_stale=True,
        ).value
        return compiled.search(question, top_k=top_k)

    def cache_snapshot(self):
        return {
            "metadata": self._metadata_cache.snapshot(),
            "snapshot": self._snapshot_cache.snapshot(),
            "compiled": self._compiled_cache.snapshot(),
        }

    def close(self):
        self._metadata_cache.close()
        self._snapshot_cache.close()
        self._compiled_cache.close()


def _knowledge_cache_namespace(engine):
    identity = engine.url.render_as_string(hide_password=True)
    if engine.url.database in {None, "", ":memory:"}:
        identity += ":" + str(id(engine))
    return "knowledge:" + hashlib.sha256(identity.encode()).hexdigest()


def invalidate_knowledge_caches(engine):
    namespace = _knowledge_cache_namespace(engine)
    for suffix in (":metadata", ":snapshot", ":compiled"):
        invalidate_cache_namespace(namespace + suffix)
    invalidate_cache_namespace("query-response")


def _serialize_snapshot(snapshot):
    payload = {
        "knowledge_base_version_id": snapshot.knowledge_base_version_id,
        "version_key": snapshot.version_key,
        "retrieval_contract_version": snapshot.retrieval_contract_version,
        "visibility_state": snapshot.visibility_state,
        "documents": [asdict(document) for document in snapshot.documents],
        "chunking_config": asdict(snapshot.chunking_config),
        "indexed_children": [
            {
                "document_version_id": item.document.document_version_id,
                "child": asdict(item.child),
                "vector": item.vector,
            }
            for item in snapshot.indexed_children
        ],
        "vector_index": asdict(snapshot.vector_index) if snapshot.vector_index else None,
    }
    return json.dumps(payload, ensure_ascii=False, allow_nan=False)


def _deserialize_snapshot(encoded):
    payload = json.loads(encoded)
    documents = tuple(
        AuthorizedDocument(
            **{
                **document,
                "content_blocks": tuple(
                    KnowledgeContentBlock(**block) for block in document["content_blocks"]
                ),
            }
        )
        for document in payload["documents"]
    )
    by_id = {document.document_version_id: document for document in documents}
    return PublishedKnowledgeBase(
        **{
            key: payload[key]
            for key in (
                "knowledge_base_version_id",
                "version_key",
                "retrieval_contract_version",
                "visibility_state",
            )
        },
        documents=documents,
        chunking_config=ChunkingConfig(**payload["chunking_config"]),
        indexed_children=tuple(
            IndexedChildChunk(
                by_id[item["document_version_id"]],
                ChildChunk(**item["child"]),
                _deserialize_sparse_vector(item["vector"]),
            )
            for item in payload["indexed_children"]
        ),
        vector_index=_deserialize_sparse_tfidf_index(
            {
                "document_count": payload["vector_index"]["document_count"],
                "document_frequency_json": payload["vector_index"]["document_frequency"],
            }
        )
        if payload["vector_index"]
        else None,
    )


def authorized_rag_from_environment() -> RagSearchService | None:
    """只有完成迁移并明确启用时，才把持久知识库接入正式问答链路。"""
    load_dotenv()
    if os.getenv("QA_CORE_KNOWLEDGE_RAG_ENABLED", "false").strip().lower() != "true":
        return None
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("启用知识库 RAG 时必须配置 QA_CORE_DATABASE_URL。")
    return DatabaseAuthorizedRagService(create_runtime_engine(database_url))


def knowledge_publisher_from_environment() -> KnowledgeBasePublisher | None:
    """为登录后的资料发布入口提供受控数据库发布器。"""
    load_dotenv()
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    return KnowledgeBasePublisher(create_runtime_engine(database_url)) if database_url else None


def _load_knowledge_base(
    connection, knowledge_base_id: str, current_time: datetime
) -> PublishedKnowledgeBase:
    base = (
        connection.execute(
            select(knowledge_base_version).where(
                knowledge_base_version.c.knowledge_base_version_id == knowledge_base_id
            )
        )
        .mappings()
        .one_or_none()
    )
    if base is None or base["visibility_state"] != "published" or base["retired_at"] is not None:
        raise AuthorizedRagError("KNOWLEDGE_BASE_NOT_PUBLISHED")
    rows = connection.execute(
        select(
            knowledge_document_version.c.document_version_id,
            knowledge_document.c.source_name,
            knowledge_document_version.c.content_text,
            knowledge_document_version.c.content_blocks_json,
            knowledge_document_version.c.authorization_state,
            knowledge_document_version.c.effective_from,
            knowledge_document_version.c.effective_until,
            knowledge_document_version.c.retired_at,
        )
        .select_from(
            knowledge_base_member.join(
                knowledge_document_version,
                knowledge_base_member.c.document_version_id
                == knowledge_document_version.c.document_version_id,
            ).join(
                knowledge_document,
                knowledge_document_version.c.knowledge_document_id
                == knowledge_document.c.knowledge_document_id,
            )
        )
        .where(knowledge_base_member.c.knowledge_base_version_id == knowledge_base_id)
        .order_by(knowledge_base_member.c.member_position)
    ).mappings()
    documents = tuple(
        AuthorizedDocument(
            document_version_id=str(row["document_version_id"]),
            source_name=str(row["source_name"]),
            text=str(row["content_text"]),
            content_blocks=(
                deserialize_content_blocks(row["content_blocks_json"])
                if row["content_blocks_json"] is not None
                else ()
            ),
            authorization_state=str(row["authorization_state"]),
            effective=(
                row["retired_at"] is None
                and _as_utc(row["effective_from"]) <= current_time
                and (
                    row["effective_until"] is None
                    or _as_utc(row["effective_until"]) >= current_time
                )
            ),
        )
        for row in rows
    )
    indexed_children, vector_index = _load_persisted_vector_index(
        connection,
        knowledge_base_id=knowledge_base_id,
        retrieval_contract_version=str(base["retrieval_contract_version"]),
        documents=documents,
    )
    return PublishedKnowledgeBase(
        knowledge_base_version_id=str(base["knowledge_base_version_id"]),
        version_key=str(base["version_key"]),
        retrieval_contract_version=str(base["retrieval_contract_version"]),
        visibility_state=str(base["visibility_state"]),
        documents=documents,
        chunking_config=deserialize_chunking_config(base["chunking_config_json"]),
        indexed_children=indexed_children,
        vector_index=vector_index,
    )


def _load_persisted_vector_index(
    connection,
    *,
    knowledge_base_id: str,
    retrieval_contract_version: str,
    documents: tuple[AuthorizedDocument, ...],
) -> tuple[tuple[IndexedChildChunk, ...], SparseTfidfIndex | None]:
    """恢复发布时产生的向量；没有该记录的历史版本才走兼容性回退。"""
    stored_index = (
        connection.execute(
            select(
                knowledge_vector_index.c.vectorizer_contract_version,
                knowledge_vector_index.c.document_count,
                knowledge_vector_index.c.document_frequency_json,
            ).where(knowledge_vector_index.c.knowledge_base_version_id == knowledge_base_id)
        )
        .mappings()
        .one_or_none()
    )
    if stored_index is None:
        return (), None
    if stored_index["vectorizer_contract_version"] != retrieval_contract_version:
        raise AuthorizedRagError("KNOWLEDGE_VECTOR_INDEX_INVALID")
    if retrieval_contract_version == LEGACY_VECTOR_CONTRACT:
        # v3 的分词跨标点拼接中文。用原授权正文在内存重建，避免新查询词配旧向量；
        # 不改写已发布的历史块、索引或 Pilot 数据。
        return (), None
    if retrieval_contract_version != RETRIEVAL_CONTRACT_VERSION:
        raise AuthorizedRagError("KNOWLEDGE_VECTOR_INDEX_INVALID")
    vector_index = _deserialize_sparse_tfidf_index(stored_index)
    documents_by_id = {document.document_version_id: document for document in documents}
    rows = connection.execute(
        select(
            knowledge_child_chunk.c.child_chunk_id,
            knowledge_child_chunk.c.parent_chunk_id,
            knowledge_child_chunk.c.document_version_id,
            knowledge_child_chunk.c.child_position,
            knowledge_child_chunk.c.content_kind,
            knowledge_child_chunk.c.content_text,
            knowledge_child_chunk.c.vector_json,
            knowledge_parent_chunk.c.content_text.label("parent_text"),
        )
        .select_from(
            knowledge_child_chunk.join(
                knowledge_parent_chunk,
                (
                    knowledge_child_chunk.c.knowledge_base_version_id
                    == knowledge_parent_chunk.c.knowledge_base_version_id
                )
                & (
                    knowledge_child_chunk.c.parent_chunk_id
                    == knowledge_parent_chunk.c.parent_chunk_id
                ),
            )
        )
        .where(knowledge_child_chunk.c.knowledge_base_version_id == knowledge_base_id)
        .order_by(
            knowledge_child_chunk.c.document_version_id,
            knowledge_child_chunk.c.child_position,
        )
    ).mappings()
    indexed_children: list[IndexedChildChunk] = []
    for row in rows:
        document_version_id = str(row["document_version_id"])
        document = documents_by_id.get(document_version_id)
        if document is None:
            raise AuthorizedRagError("KNOWLEDGE_VECTOR_INDEX_INVALID")
        vector = _deserialize_sparse_vector(row["vector_json"])
        indexed_children.append(
            IndexedChildChunk(
                document=document,
                child=ChildChunk(
                    chunk_id=str(row["child_chunk_id"]),
                    parent_chunk_id=str(row["parent_chunk_id"]),
                    document_version_id=document_version_id,
                    child_position=int(row["child_position"]),
                    content_kind=str(row["content_kind"]),
                    text=str(row["content_text"]),
                    parent_text=str(row["parent_text"]),
                ),
                vector=vector,
            )
        )
    if len(indexed_children) != vector_index.document_count:
        raise AuthorizedRagError("KNOWLEDGE_VECTOR_INDEX_INVALID")
    return tuple(indexed_children), vector_index


def _deserialize_sparse_tfidf_index(value: object) -> SparseTfidfIndex:
    if not isinstance(value, Mapping):
        raise AuthorizedRagError("KNOWLEDGE_VECTOR_INDEX_INVALID")
    document_count = value.get("document_count")
    document_frequency = value.get("document_frequency_json")
    if (
        type(document_count) is not int
        or document_count <= 0
        or not isinstance(document_frequency, dict)
    ):
        raise AuthorizedRagError("KNOWLEDGE_VECTOR_INDEX_INVALID")
    normalized_frequency: dict[str, int] = {}
    for token, frequency in document_frequency.items():
        if (
            not isinstance(token, str)
            or type(frequency) is not int
            or not 0 < frequency <= document_count
        ):
            raise AuthorizedRagError("KNOWLEDGE_VECTOR_INDEX_INVALID")
        normalized_frequency[token] = frequency
    return SparseTfidfIndex(
        document_count=document_count,
        document_frequency=normalized_frequency,
    )


def _deserialize_sparse_vector(value: object) -> dict[str, float]:
    if not isinstance(value, Mapping):
        raise AuthorizedRagError("KNOWLEDGE_VECTOR_INDEX_INVALID")
    vector: dict[str, float] = {}
    for token, weight in value.items():
        if (
            not isinstance(token, str)
            or isinstance(weight, bool)
            or not isinstance(weight, (int, float))
            or not math.isfinite(float(weight))
            or weight < 0
        ):
            raise AuthorizedRagError("KNOWLEDGE_VECTOR_INDEX_INVALID")
        vector[token] = float(weight)
    return vector


def _validate_publication_input(
    version_key: str, documents: tuple[KnowledgeDocumentInput, ...], published_at: datetime
) -> None:
    if not _VERSION_KEY_PATTERN.fullmatch(version_key):
        raise KnowledgeStoreError("KNOWLEDGE_BASE_VERSION_KEY_INVALID")
    _validate_document_inputs(documents, published_at)


def _validate_document_inputs(
    documents: tuple[KnowledgeDocumentInput, ...], published_at: datetime
) -> None:
    if not documents:
        raise KnowledgeStoreError("MISSING_AUTHORIZED_DOCUMENTS")
    source_names: set[str] = set()
    for document in documents:
        if (
            not document.source_name.strip()
            or (not document.text.strip() and not document.content_blocks)
            or not document.authorization_scope_ref.strip()
        ):
            raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_REQUIRED_FIELD_MISSING")
        if document.document_kind not in _DOCUMENT_KINDS:
            raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_KIND_INVALID")
        if document.source_name in source_names:
            raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_SOURCE_DUPLICATED")
        source_names.add(document.source_name)
        if document.effective_until is not None and document.effective_until.tzinfo is None:
            raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_EFFECTIVE_UNTIL_INVALID")
        if document.effective_until is not None and document.effective_until < published_at:
            raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_EFFECTIVE_UNTIL_EXPIRED")


def _prepare_documents(
    documents: tuple[KnowledgeDocumentInput, ...],
) -> tuple[_PreparedKnowledgeDocument, ...]:
    prepared: list[_PreparedKnowledgeDocument] = []
    for item in documents:
        try:
            blocks = normalize_content_blocks(text=item.text, content_blocks=item.content_blocks)
        except KnowledgeChunkingError as error:
            raise KnowledgeStoreError(str(error)) from error
        fingerprint = content_fingerprint(blocks)
        prepared.append(
            _PreparedKnowledgeDocument(
                item=item,
                content_blocks=blocks,
                rendered_text=render_content_text(blocks),
                content_sha256=hashlib.sha256(fingerprint.encode("utf-8")).hexdigest(),
                content_md5=content_md5(blocks),
            )
        )
    return tuple(prepared)


def _duplicated_content_source_names(
    documents: tuple[_PreparedKnowledgeDocument, ...],
) -> tuple[str, ...]:
    counts: dict[str, int] = {}
    for document in documents:
        counts[document.content_md5] = counts.get(document.content_md5, 0) + 1
    return tuple(
        document.item.source_name for document in documents if counts[document.content_md5] > 1
    )


def _stored_content_md5s(connection, documents: tuple[_PreparedKnowledgeDocument, ...]) -> set[str]:
    content_md5s = {document.content_md5 for document in documents}
    if not content_md5s:
        return set()
    return {
        str(value)
        for value in connection.execute(
            select(knowledge_document_version.c.content_md5).where(
                knowledge_document_version.c.content_md5.in_(content_md5s)
            )
        ).scalars()
    }


def _manifest_sha256(document_versions: list[dict[str, object]]) -> str:
    try:
        material = "\n".join(
            f"{item['document_version_id']}:{item['sha256']}" for item in document_versions
        )
    except (KeyError, TypeError) as error:
        raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_VERSION_INVALID") from error
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _as_utc(value: object) -> datetime:
    if not isinstance(value, datetime):
        raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_EFFECTIVE_TIME_INVALID")
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
