# =============================================================================
# QA Core 模块说明：backend/app/observability.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""最小结构化日志：只允许白名单元数据，避免把业务内容写入日志。"""

from __future__ import annotations

import json
import logging
import os
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import Lock
from typing import Any, Iterator
from uuid import UUID, uuid4

from app.settings import load_dotenv

LOGGER_NAME = "qa_core"
LOG_FILE_NAME = "qa-core.jsonl"
DEFAULT_LOG_MAX_BYTES = 1_048_576
DEFAULT_LOG_BACKUP_COUNT = 14
API_ENDPOINT_GROUPS = frozenset(
    {
        "health",
        "auth",
        "chat",
        "imports",
        "knowledge",
        "agents",
        "commerce",
        "system",
        "other",
    }
)
API_LATENCY_BUCKETS_MS = (5, 10, 20, 50, 100, 250, 500, 1_000, 2_500, 5_000)
SAFE_METADATA_FIELDS = frozenset(
    {
        "request_id",
        "correlation_id",
        "route_template",
        "route_decision",
        "http_method",
        "http_status",
        "outcome",
        "reason_code",
        "latency_ms",
        "environment",
        "task_id",
        "task_state",
        "tool_name",
    }
)
_correlation_id: ContextVar[str | None] = ContextVar("qa_core_correlation_id", default=None)


class ApiRequestMetrics:
    """进程内 API 指标：只按固定端点组和状态类别聚合，绝不保存单次请求内容。"""

    def __init__(self) -> None:
        self._lock = Lock()
        self.reset()

    def reset(self) -> None:
        """重新开始一个进程窗口；仅供进程启动和公开合成测试使用。"""
        with self._lock:
            self._started_at = datetime.now(UTC)
            self._total_requests = 0
            self._server_error_requests = 0
            self._client_error_requests = 0
            self._latency_total_ms = 0
            self._latency_min_ms: int | None = None
            self._latency_max_ms: int | None = None
            self._latency_buckets: Counter[int | None] = Counter()
            self._request_series: Counter[tuple[str, str, str]] = Counter()

    def record(self, *, endpoint_group: str, status_code: int, latency_ms: int) -> None:
        """记录一次已完成请求的低基数聚合结果。"""
        if endpoint_group not in API_ENDPOINT_GROUPS:
            raise ValueError("API_METRIC_ENDPOINT_GROUP_NOT_ALLOWED")
        safe_latency_ms = max(0, int(latency_ms))
        status_class = _http_status_class(status_code)
        outcome = _api_outcome(status_code)
        with self._lock:
            self._total_requests += 1
            self._client_error_requests += int(status_class == "4xx")
            self._server_error_requests += int(status_class == "5xx")
            self._latency_total_ms += safe_latency_ms
            self._latency_min_ms = (
                safe_latency_ms
                if self._latency_min_ms is None
                else min(self._latency_min_ms, safe_latency_ms)
            )
            self._latency_max_ms = (
                safe_latency_ms
                if self._latency_max_ms is None
                else max(self._latency_max_ms, safe_latency_ms)
            )
            self._latency_buckets[_latency_bucket_upper_bound(safe_latency_ms)] += 1
            self._request_series[(endpoint_group, status_class, outcome)] += 1

    def snapshot(self) -> dict[str, object]:
        """返回自本进程启动起的受控聚合快照，不返回请求、用户或业务数据。"""
        with self._lock:
            total = self._total_requests
            request_series = [
                {
                    "endpoint_group": endpoint_group,
                    "http_status_class": status_class,
                    "outcome": outcome,
                    "request_count": count,
                }
                for (endpoint_group, status_class, outcome), count in sorted(
                    self._request_series.items()
                )
            ]
            return {
                "window_started_at": self._started_at,
                "total_requests": total,
                "client_error_requests": self._client_error_requests,
                "server_error_requests": self._server_error_requests,
                "client_error_rate": _rate(self._client_error_requests, total),
                "server_error_rate": _rate(self._server_error_requests, total),
                "latency": {
                    "sample_count": total,
                    "average_ms": round(self._latency_total_ms / total, 2) if total else None,
                    "min_ms": self._latency_min_ms,
                    "max_ms": self._latency_max_ms,
                    "p50_upper_bound_ms": _histogram_quantile_upper_bound(
                        self._latency_buckets, total, 0.50
                    ),
                    "p95_upper_bound_ms": _histogram_quantile_upper_bound(
                        self._latency_buckets, total, 0.95
                    ),
                },
                "request_series": request_series,
            }


def _http_status_class(status_code: int) -> str:
    """将状态码折叠为固定四类，避免把任意错误详情变成指标标签。"""
    if 200 <= status_code < 300:
        return "2xx"
    if 300 <= status_code < 400:
        return "3xx"
    if 400 <= status_code < 500:
        return "4xx"
    if 500 <= status_code < 600:
        return "5xx"
    return "other"


def _api_outcome(status_code: int) -> str:
    if status_code >= 500:
        return "server_error"
    if status_code >= 400:
        return "client_error"
    return "success"


def _latency_bucket_upper_bound(latency_ms: int) -> int | None:
    return next(
        (upper_bound for upper_bound in API_LATENCY_BUCKETS_MS if latency_ms <= upper_bound), None
    )


def _histogram_quantile_upper_bound(
    buckets: Counter[int | None], total: int, quantile: float
) -> int | None:
    if total == 0:
        return None
    required_samples = max(1, int(total * quantile + 0.999999))
    observed = 0
    for upper_bound in (*API_LATENCY_BUCKETS_MS, None):
        observed += buckets[upper_bound]
        if observed >= required_samples:
            return upper_bound
    return None


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


api_request_metrics = ApiRequestMetrics()


class JsonEventFormatter(logging.Formatter):
    """将受控事件序列化为单行 JSON；不从 LogRecord 读取任意自定义字段。"""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "event_name": getattr(record, "event_name", "application.log"),
            "event_version": "v1",
            "service": "nes-ai-qa-core",
            "component": getattr(record, "component", "api"),
        }
        metadata = getattr(record, "metadata", {})
        if isinstance(metadata, dict):
            payload.update({key: metadata[key] for key in SAFE_METADATA_FIELDS & metadata.keys()})
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def get_logger() -> logging.Logger:
    """返回不向 root logger 传播的 QA Core JSON logger。"""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not any(getattr(handler, "_qa_core_json_handler", False) for handler in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonEventFormatter())
        handler._qa_core_json_handler = True  # type: ignore[attr-defined]
        logger.addHandler(handler)
    return logger


def _remove_file_handlers() -> None:
    """移除本模块创建的文件 handler，供受控重配与测试清理使用。"""
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        if getattr(handler, "_qa_core_file_handler", False):
            logger.removeHandler(handler)
            handler.close()


def _private_log_root_from_environment() -> Path | None:
    """返回已通过 Pilot 私有根边界检查的日志目录，或在默认关闭时返回空。"""
    load_dotenv()
    enabled = os.getenv("QA_CORE_LOGGING_ENABLED", "false").strip().lower() == "true"
    if not enabled:
        return None

    if os.getenv("QA_CORE_ENV", "").strip().lower() != "pilot":
        raise RuntimeError("PRIVATE_FILE_LOGGING_REQUIRES_PILOT")
    if os.getenv("QA_CORE_TESTING", "false").strip().lower() == "true":
        raise RuntimeError("PRIVATE_FILE_LOGGING_FORBIDDEN_IN_TEST")

    private_root_value = os.getenv("QA_CORE_PRIVATE_ROOT", "").strip()
    log_root_value = os.getenv("QA_CORE_LOG_ROOT", "").strip()
    if not private_root_value or not log_root_value:
        raise RuntimeError("PRIVATE_FILE_LOGGING_NOT_CONFIGURED")

    private_root = Path(private_root_value).expanduser().resolve()
    log_root = Path(log_root_value).expanduser().resolve()
    try:
        log_root.relative_to(private_root)
    except ValueError as error:
        raise RuntimeError("LOG_ROOT_OUTSIDE_PRIVATE_ROOT") from error
    return log_root


def configure_private_file_logging(
    log_root: Path,
    *,
    max_bytes: int = DEFAULT_LOG_MAX_BYTES,
    backup_count: int = DEFAULT_LOG_BACKUP_COUNT,
) -> Path:
    """将白名单 JSON 日志写入一个受控目录，并限制单文件大小和历史数量。"""
    if max_bytes <= 0 or backup_count < 0:
        raise ValueError("INVALID_LOG_ROTATION_CONFIGURATION")

    resolved_root = log_root.expanduser().resolve()
    resolved_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(resolved_root, 0o700)
    except OSError:
        # 目录可能由受控挂载创建；打开文件失败时会由 handler 给出明确异常。
        pass

    logger = get_logger()
    _remove_file_handlers()
    log_path = resolved_root / LOG_FILE_NAME
    handler = RotatingFileHandler(
        log_path,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    try:
        os.chmod(log_path, 0o600)
    except OSError:
        pass
    handler.setFormatter(JsonEventFormatter())
    handler._qa_core_file_handler = True  # type: ignore[attr-defined]
    logger.addHandler(handler)
    return log_path


def configure_private_file_logging_from_environment() -> Path | None:
    """仅在显式 Pilot 配置下启用私有文件日志；默认保持终端输出。"""
    log_root = _private_log_root_from_environment()
    if log_root is None:
        return None
    return configure_private_file_logging(log_root)


def log_event(event_name: str, *, component: str, **metadata: object) -> None:
    """记录允许的受控元数据；未知字段（含问题和答案）一律丢弃。"""
    safe_metadata = {key: value for key, value in metadata.items() if key in SAFE_METADATA_FIELDS}
    correlation_id = current_correlation_id()
    if correlation_id is not None:
        safe_metadata.setdefault("correlation_id", correlation_id)
    get_logger().info(
        event_name,
        extra={"event_name": event_name, "component": component, "metadata": safe_metadata},
    )


def new_correlation_id() -> str:
    """生成不含业务含义、可跨同步与异步链路传递的随机 UUID。"""
    return str(uuid4())


def normalize_correlation_id(correlation_id: str | None) -> str:
    """只接受服务端生成或受控存储的 UUID，拒绝任意业务文本。"""
    resolved = correlation_id or new_correlation_id()
    try:
        UUID(resolved)
    except (TypeError, ValueError) as error:
        raise ValueError("CORRELATION_ID_INVALID") from error
    return resolved


def current_correlation_id() -> str | None:
    """返回当前链路的关联 ID；未建立上下文时不伪造已有链路。"""
    return _correlation_id.get()


@contextmanager
def correlation_context(correlation_id: str | None = None) -> Iterator[str]:
    """在当前执行单元绑定一个 UUID，并在结束后恢复上层上下文。"""
    resolved = normalize_correlation_id(correlation_id)
    token = _correlation_id.set(resolved)
    try:
        yield resolved
    finally:
        _correlation_id.reset(token)
