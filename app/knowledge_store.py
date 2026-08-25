"""授权知识库的持久化发布与查询时装载。"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.engine import Engine

from app.authorized_rag import (
    AuthorizedDocument,
    AuthorizedRagError,
    AuthorizedRagResult,
    AuthorizedRagService,
    PublishedKnowledgeBase,
)
from app.import_models import (
    knowledge_base_member,
    knowledge_base_version,
    knowledge_document,
    knowledge_document_version,
)
from app.runtime_reliability import create_runtime_engine
from app.settings import load_dotenv

RETRIEVAL_CONTRACT_VERSION = "retrieval-local-tfidf-v1"
_VERSION_KEY_PATTERN = re.compile(r"[a-z0-9][a-z0-9._-]{2,127}")
_DOCUMENT_KINDS = {"PRODUCT_MATERIAL", "POLICY", "FAQ", "SOP", "METRIC_DEFINITION"}


class KnowledgeStoreError(ValueError):
    """知识文档的授权、版本或发布合同不满足。"""


@dataclass(frozen=True)
class KnowledgeDocumentInput:
    source_name: str
    document_kind: str
    text: str
    authorization_scope_ref: str
    effective_until: datetime | None = None
    external_processing_allowed: bool = False


@dataclass(frozen=True)
class KnowledgeBasePublication:
    knowledge_base_version_id: str
    version_key: str
    document_count: int
    index_manifest_sha256: str


@dataclass(frozen=True)
class KnowledgeDocumentSummary:
    """知识库管理页的安全资料摘要，不携带正文或内容指纹。"""

    source_name: str
    document_kind: str
    authorization_scope_ref: str


@dataclass(frozen=True)
class KnowledgeBaseVersionSummary:
    """用于版本查看的受控元数据。"""

    knowledge_base_version_id: str
    version_key: str
    visibility_state: str
    published_at: datetime | None
    retired_at: datetime | None
    documents: tuple[KnowledgeDocumentSummary, ...]


class RagSearchService(Protocol):
    def search(self, question: str, *, top_k: int = 3) -> AuthorizedRagResult: ...


class KnowledgeBasePublisher:
    """将已确认授权和有效期的文档集合原子发布为一个知识库版本。"""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def publish(
        self,
        *,
        version_key: str,
        documents: tuple[KnowledgeDocumentInput, ...],
        now: datetime | None = None,
    ) -> KnowledgeBasePublication:
        published_at = now or datetime.now(UTC)
        _validate_publication_input(version_key, documents, published_at)
        document_versions: list[dict[str, str]] = []
        with self.engine.begin() as connection:
            existing_version = connection.execute(
                select(knowledge_base_version.c.knowledge_base_version_id).where(
                    knowledge_base_version.c.version_key == version_key
                )
            ).scalar_one_or_none()
            if existing_version is not None:
                raise KnowledgeStoreError("KNOWLEDGE_BASE_VERSION_KEY_EXISTS")

            for item in documents:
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
                content_sha256 = hashlib.sha256(item.text.encode("utf-8")).hexdigest()
                document_version_id = connection.execute(
                    select(knowledge_document_version.c.document_version_id).where(
                        knowledge_document_version.c.knowledge_document_id == document_id,
                        knowledge_document_version.c.content_sha256 == content_sha256,
                    )
                ).scalar_one_or_none()
                if document_version_id is None:
                    document_version_id = str(uuid4())
                    connection.execute(
                        knowledge_document_version.insert().values(
                            document_version_id=document_version_id,
                            knowledge_document_id=document_id,
                            content_text=item.text,
                            content_sha256=content_sha256,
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
                    {"document_version_id": str(document_version_id), "sha256": content_sha256}
                )

            manifest = _manifest_sha256(document_versions)
            knowledge_base_version_id = str(uuid4())
            connection.execute(
                knowledge_base_version.insert().values(
                    knowledge_base_version_id=knowledge_base_version_id,
                    version_key=version_key,
                    retrieval_contract_version=RETRIEVAL_CONTRACT_VERSION,
                    index_manifest_sha256=manifest,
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
        return KnowledgeBasePublication(
            knowledge_base_version_id=knowledge_base_version_id,
            version_key=version_key,
            document_count=len(documents),
            index_manifest_sha256=manifest,
        )

    def list_versions(self, *, limit: int = 20) -> tuple[KnowledgeBaseVersionSummary, ...]:
        """返回可管理的版本与资料登记摘要，不读取或返回资料正文。"""
        if not 1 <= limit <= 50:
            raise KnowledgeStoreError("KNOWLEDGE_BASE_LIST_LIMIT_INVALID")
        with self.engine.connect() as connection:
            bases = connection.execute(
                select(
                    knowledge_base_version.c.knowledge_base_version_id,
                    knowledge_base_version.c.version_key,
                    knowledge_base_version.c.visibility_state,
                    knowledge_base_version.c.published_at,
                    knowledge_base_version.c.retired_at,
                )
                .order_by(knowledge_base_version.c.created_at.desc())
                .limit(limit)
            ).mappings()
            return tuple(
                KnowledgeBaseVersionSummary(
                    knowledge_base_version_id=str(base["knowledge_base_version_id"]),
                    version_key=str(base["version_key"]),
                    visibility_state=str(base["visibility_state"]),
                    published_at=base["published_at"],
                    retired_at=base["retired_at"],
                    documents=tuple(
                        KnowledgeDocumentSummary(
                            source_name=str(document["source_name"]),
                            document_kind=str(document["document_kind"]),
                            authorization_scope_ref=str(document["authorization_scope_ref"]),
                        )
                        for document in connection.execute(
                            select(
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


class DatabaseAuthorizedRagService:
    """每次检索只装载当前已发布知识库，避免旧版本常驻于进程内。"""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def search(self, question: str, *, top_k: int = 3) -> AuthorizedRagResult:
        current_time = datetime.now(UTC)
        with self.engine.connect() as connection:
            knowledge_base_id = connection.execute(
                select(knowledge_base_version.c.knowledge_base_version_id).where(
                    knowledge_base_version.c.visibility_state == "published",
                    knowledge_base_version.c.retired_at.is_(None),
                )
            ).scalar_one_or_none()
            if knowledge_base_id is None:
                raise AuthorizedRagError("MISSING_AUTHORIZED_DOCUMENTS")
            snapshot = _load_knowledge_base(connection, str(knowledge_base_id), current_time)
        return AuthorizedRagService(snapshot).search(question, top_k=top_k)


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
            knowledge_document_version.c.authorization_state,
            knowledge_document_version.c.effective_from,
            knowledge_document_version.c.effective_until,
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
            authorization_state=str(row["authorization_state"]),
            effective=(
                _as_utc(row["effective_from"]) <= current_time
                and (
                    row["effective_until"] is None
                    or _as_utc(row["effective_until"]) >= current_time
                )
            ),
        )
        for row in rows
    )
    return PublishedKnowledgeBase(
        knowledge_base_version_id=str(base["knowledge_base_version_id"]),
        version_key=str(base["version_key"]),
        retrieval_contract_version=str(base["retrieval_contract_version"]),
        visibility_state=str(base["visibility_state"]),
        documents=documents,
    )


def _validate_publication_input(
    version_key: str, documents: tuple[KnowledgeDocumentInput, ...], published_at: datetime
) -> None:
    if not _VERSION_KEY_PATTERN.fullmatch(version_key):
        raise KnowledgeStoreError("KNOWLEDGE_BASE_VERSION_KEY_INVALID")
    if not documents:
        raise KnowledgeStoreError("MISSING_AUTHORIZED_DOCUMENTS")
    source_names: set[str] = set()
    for document in documents:
        if (
            not document.source_name.strip()
            or not document.text.strip()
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


def _manifest_sha256(document_versions: list[dict[str, str]]) -> str:
    material = "\n".join(
        f"{item['document_version_id']}:{item['sha256']}" for item in document_versions
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _as_utc(value: object) -> datetime:
    if not isinstance(value, datetime):
        raise KnowledgeStoreError("KNOWLEDGE_DOCUMENT_EFFECTIVE_TIME_INVALID")
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
