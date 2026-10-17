# =============================================================================
# QA Core 模块说明：backend/app/bailian.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""阿里云百炼 Embedding/Rerank 适配器，以及不影响本地演示的分级降级。"""

from __future__ import annotations

import hashlib
import json
import math
import ssl
import time
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import certifi

from app.ai_metrics import ai_runtime_metrics
from app.retrieval import RetrievalOutcome, SearchResult, TfidfRetriever
from app.settings import BailianRagSettings, get_bailian_rag_settings


class BailianRequestError(RuntimeError):
    """只暴露固定错误类别，不携带密钥、请求正文或云端原始响应。"""

    def __init__(self, category: str) -> None:
        super().__init__(f"百炼调用失败：{category}")
        self.category = category


class LocalFallbackRetriever:
    """配置不完整时仍可工作的本地检索器。"""

    def __init__(self, local: TfidfRetriever, reason: str) -> None:
        self.local = local
        self.reason = reason

    def search(self, question: str, top_k: int = 3) -> list[SearchResult]:
        return self.retrieve(question, top_k=top_k).results

    def retrieve(self, question: str, top_k: int = 3) -> RetrievalOutcome:
        outcome = self.local.retrieve(question, top_k=top_k)
        return RetrievalOutcome(
            results=outcome.results,
            mode="tfidf_fallback",
            degraded_reason=self.reason,
        )


class EmbeddingCache:
    """以文本哈希为键保存向量；不在缓存中保存原始文档内容。"""

    VERSION = 1

    def __init__(self, path: Path, model: str, dimensions: int) -> None:
        self.path = path
        self.model = model
        self.dimensions = dimensions
        self._lock = Lock()
        self._vectors = self._load()

    def get(self, text: str) -> list[float] | None:
        with self._lock:
            vector = self._vectors.get(_text_hash(text))
        ai_runtime_metrics.record_cache_access(
            cache_kind="embedding_vector", hit=vector is not None
        )
        return list(vector) if vector is not None else None

    def set_many(self, texts: list[str], vectors: list[list[float]]) -> None:
        if len(texts) != len(vectors):
            raise ValueError("缓存文本与向量数量不一致")
        with self._lock:
            for text, vector in zip(texts, vectors):
                _validate_vector(vector, self.dimensions)
                self._vectors[_text_hash(text)] = list(vector)
            self._save()

    def _load(self) -> dict[str, list[float]]:
        if not self.path.exists():
            return {}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            if (
                payload.get("version") != self.VERSION
                or payload.get("model") != self.model
                or payload.get("dimensions") != self.dimensions
            ):
                return {}
            vectors = payload.get("vectors", {})
            if not isinstance(vectors, dict):
                return {}
            valid: dict[str, list[float]] = {}
            for key, vector in vectors.items():
                if not isinstance(key, str) or not isinstance(vector, list):
                    continue
                try:
                    _validate_vector(vector, self.dimensions)
                except BailianRequestError:
                    continue
                valid[key] = [float(value) for value in vector]
            return valid
        except (OSError, json.JSONDecodeError, TypeError):
            return {}

    def _save(self) -> None:
        payload = {
            "version": self.VERSION,
            "model": self.model,
            "dimensions": self.dimensions,
            "vectors": self._vectors,
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(self.path.suffix + ".tmp")
            temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            temporary.replace(self.path)
        except OSError:
            # 缓存失败不能中断问答；下次只会重新请求文档向量。
            return


class BailianClient:
    """使用标准库调用百炼，避免为低配置电脑增加大型 SDK 依赖。"""

    EMBEDDING_BATCH_SIZE = 10

    def __init__(self, settings: BailianRagSettings) -> None:
        self.settings = settings
        # Python.org 在部分旧版 macOS 上不会自动绑定系统钥匙串的根证书。
        # 显式使用 certifi 的可信 CA 集，保持主机名检查和证书校验开启。
        self.ssl_context = ssl.create_default_context(cafile=certifi.where())

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.EMBEDDING_BATCH_SIZE):
            batch = texts[start : start + self.EMBEDDING_BATCH_SIZE]
            response = self._post_json(
                self.settings.embedding_url,
                {
                    "model": self.settings.embedding_model,
                    "input": batch,
                    "dimensions": self.settings.embedding_dimensions,
                },
            )
            data = response.get("data")
            if not isinstance(data, list) or len(data) != len(batch):
                raise BailianRequestError("invalid_response")
            ordered: list[list[float] | None] = [None] * len(batch)
            for item in data:
                if not isinstance(item, dict):
                    raise BailianRequestError("invalid_response")
                index = item.get("index")
                vector = item.get("embedding")
                if (
                    type(index) is not int
                    or not 0 <= index < len(batch)
                    or not isinstance(vector, list)
                ):
                    raise BailianRequestError("invalid_response")
                _validate_vector(vector, self.settings.embedding_dimensions)
                parsed = [float(value) for value in vector]
                ordered[index] = parsed
            if any(vector is None for vector in ordered):
                raise BailianRequestError("invalid_response")
            vectors.extend(vector for vector in ordered if vector is not None)
        return vectors

    def rerank(self, query: str, documents: list[str], top_n: int) -> list[tuple[int, float]]:
        if type(top_n) is not int or top_n <= 0:
            raise ValueError("top_n 必须是正整数")
        if not documents:
            return []
        response = self._post_json(
            self.settings.rerank_url,
            {
                "model": self.settings.rerank_model,
                "query": query,
                "documents": documents,
                "top_n": min(top_n, len(documents)),
                "instruct": "Given an e-commerce question, rank passages that directly provide a reliable answer.",
            },
        )
        data = response.get("results")
        if not isinstance(data, list) or not data:
            raise BailianRequestError("invalid_response")
        ranked: list[tuple[int, float]] = []
        seen: set[int] = set()
        for item in data:
            if not isinstance(item, dict):
                raise BailianRequestError("invalid_response")
            index = item.get("index")
            score = item.get("relevance_score")
            if (
                type(index) is not int
                or not 0 <= index < len(documents)
                or index in seen
                or isinstance(score, bool)
                or not isinstance(score, (int, float))
                or not math.isfinite(float(score))
            ):
                raise BailianRequestError("invalid_response")
            seen.add(index)
            ranked.append((index, float(score)))
        if len(ranked) != min(top_n, len(documents)):
            raise BailianRequestError("invalid_response")
        return sorted(ranked, key=lambda item: (-item[1], item[0]))

    def _post_json(self, url: str, body: dict[str, object]) -> dict[str, object]:
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        attempts = self.settings.max_retries + 1
        for attempt in range(attempts):
            request = Request(
                url,
                data=encoded,
                headers={
                    "Authorization": f"Bearer {self.settings.api_key}",
                    "Content-Type": "application/json",
                    "User-Agent": "nes-ai-qa-core/1.1",
                },
                method="POST",
            )
            try:
                with urlopen(
                    request,
                    timeout=self.settings.timeout_seconds,
                    context=self.ssl_context,
                ) as response:
                    try:
                        payload = json.loads(response.read().decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as error:
                        raise BailianRequestError("invalid_response") from error
                    if not isinstance(payload, dict):
                        raise BailianRequestError("invalid_response")
                    return payload
            except HTTPError as error:
                category = "rate_limited" if error.code == 429 else "provider_error"
                retryable = error.code == 429 or error.code >= 500
                if retryable and attempt + 1 < attempts:
                    _retry_pause(attempt)
                    continue
                raise BailianRequestError(category) from error
            except (URLError, TimeoutError, OSError) as error:
                if _is_tls_verification_error(error):
                    # 证书错误不能通过重试或降低校验级别解决。
                    raise BailianRequestError("tls_error") from error
                category = "timeout" if _is_timeout(error) else "network_error"
                if attempt + 1 < attempts:
                    _retry_pause(attempt)
                    continue
                raise BailianRequestError(category) from error
        raise BailianRequestError("provider_error")


class BailianRetriever:
    """百炼语义召回 + 重排；每一层都能安全降级。"""

    def __init__(
        self,
        chunks: list[str],
        sources: list[str],
        settings: BailianRagSettings,
        cache_path: Path,
    ) -> None:
        self.chunks = chunks
        self.sources = sources
        self.settings = settings
        self.local = TfidfRetriever(chunks, sources=sources)
        self.client = BailianClient(settings)
        self.cache = EmbeddingCache(
            cache_path, settings.embedding_model, settings.embedding_dimensions
        )
        self._document_vectors: list[list[float]] | None = None
        self._vector_lock = Lock()

    def search(self, question: str, top_k: int = 3) -> list[SearchResult]:
        return self.retrieve(question, top_k=top_k).results

    def prepare_index(self) -> int:
        """显式完成文档向量准备，便于将离线索引与在线查询分阶段计时。"""
        return len(self._get_document_vectors())

    def retrieve(self, question: str, top_k: int = 3) -> RetrievalOutcome:
        if type(top_k) is not int or top_k <= 0:
            raise ValueError("top_k 必须大于 0")
        try:
            candidates = self._embedding_candidates(question)
        except BailianRequestError as error:
            local = self.local.retrieve(question, top_k=top_k)
            return RetrievalOutcome(
                results=local.results,
                mode="tfidf_fallback",
                degraded_reason=error.category,
            )

        selected = candidates[:top_k]
        try:
            reranked = self.client.rerank(question, [item.text for item in candidates], top_n=top_k)
            selected = [
                SearchResult(
                    text=candidates[index].text,
                    score=score,
                    position=candidates[index].position,
                    source=candidates[index].source,
                )
                for index, score in reranked
            ]
            return RetrievalOutcome(
                results=selected,
                mode="cloud_embedding_rerank",
                rerank_applied=True,
            )
        except BailianRequestError as error:
            return RetrievalOutcome(
                results=selected,
                mode="cloud_embedding",
                degraded_reason=error.category,
            )

    def _embedding_candidates(self, question: str) -> list[SearchResult]:
        document_vectors = self._get_document_vectors()
        query_vector = self.client.embed_texts([question])[0]
        ranked = [
            SearchResult(
                text=chunk,
                score=_dense_cosine(query_vector, vector),
                position=index + 1,
                source=self.sources[index],
            )
            for index, (chunk, vector) in enumerate(zip(self.chunks, document_vectors))
        ]
        ranked.sort(key=lambda item: item.score, reverse=True)
        return ranked[: min(self.settings.candidate_k, len(ranked))]

    def _get_document_vectors(self) -> list[list[float]]:
        with self._vector_lock:
            if self._document_vectors is not None:
                return self._document_vectors
            vectors: list[list[float] | None] = [self.cache.get(text) for text in self.chunks]
            missing_positions = [index for index, vector in enumerate(vectors) if vector is None]
            if missing_positions:
                missing_texts = [self.chunks[index] for index in missing_positions]
                embedded = self.client.embed_texts(missing_texts)
                self.cache.set_many(missing_texts, embedded)
                for index, vector in zip(missing_positions, embedded):
                    vectors[index] = vector
            if any(vector is None for vector in vectors):
                raise BailianRequestError("invalid_response")
            self._document_vectors = [vector for vector in vectors if vector is not None]
            return self._document_vectors


def build_retriever(chunks: list[str], sources: list[str], cache_path: Path):
    """按配置构建云端或本地检索器；模块导入和构建阶段都不会联网。"""
    local = TfidfRetriever(chunks, sources=sources)
    try:
        settings = get_bailian_rag_settings()
    except RuntimeError:
        return LocalFallbackRetriever(local, "configuration_error")
    if settings is None:
        return local
    return BailianRetriever(chunks, sources, settings, cache_path)


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _validate_vector(vector: list[object], dimensions: int) -> None:
    if len(vector) != dimensions:
        raise BailianRequestError("invalid_response")
    for value in vector:
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
        ):
            raise BailianRequestError("invalid_response")


def _dense_cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        raise BailianRequestError("invalid_response")
    numerator = sum(a * b for a, b in zip(left, right))
    left_length = math.sqrt(sum(value * value for value in left))
    right_length = math.sqrt(sum(value * value for value in right))
    if not left_length or not right_length:
        return 0.0
    return numerator / (left_length * right_length)


def _retry_pause(attempt: int) -> None:
    time.sleep(min(0.25 * (2**attempt), 1.0))


def _is_timeout(error: BaseException) -> bool:
    reason = getattr(error, "reason", None)
    return isinstance(error, TimeoutError) or isinstance(reason, TimeoutError)


def _is_tls_verification_error(error: BaseException) -> bool:
    reason = getattr(error, "reason", None)
    return isinstance(error, ssl.SSLCertVerificationError) or isinstance(
        reason,
        ssl.SSLCertVerificationError,
    )
