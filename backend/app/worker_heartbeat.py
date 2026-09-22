# =============================================================================
# QA Core 模块说明：backend/app/worker_heartbeat.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""仅用于 Pilot Worker 存活证明的私有心跳文件。

心跳内容只包含时间与进程号，不包含任务、文件、账号或业务数据。Web
进程只读取该文件的最新时间，不能把 LaunchAgent 已安装误判为 Worker 存活。
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

_DEFAULT_INTERVAL_SECONDS = 20
_DEFAULT_MAX_AGE_SECONDS = 90
_thread_lock = threading.Lock()
_stop_event: threading.Event | None = None
_thread: threading.Thread | None = None


@dataclass(frozen=True)
class WorkerHeartbeat:
    observed_at: datetime
    process_id: int


def heartbeat_path_from_environment() -> Path | None:
    """返回私有运行区内的路径；非 Pilot 或缺少私有根目录时不启用。"""
    if os.getenv("QA_CORE_ENV", "").strip().lower() != "pilot":
        return None
    configured = os.getenv("QA_CORE_WORKER_HEARTBEAT_FILE", "").strip()
    if configured:
        return Path(configured).expanduser()
    private_root = os.getenv("QA_CORE_PRIVATE_ROOT", "").strip()
    if not private_root:
        return None
    return (
        Path(private_root).expanduser() / "runtime" / "pilot-import" / "worker" / "heartbeat.json"
    )


def heartbeat_max_age_seconds() -> int:
    return _bounded_seconds(
        "QA_CORE_WORKER_HEARTBEAT_MAX_AGE_SECONDS", _DEFAULT_MAX_AGE_SECONDS, 30, 600
    )


def heartbeat_interval_seconds() -> int:
    return _bounded_seconds(
        "QA_CORE_WORKER_HEARTBEAT_INTERVAL_SECONDS", _DEFAULT_INTERVAL_SECONDS, 5, 120
    )


def write_worker_heartbeat(*, now: datetime | None = None, path: Path | None = None) -> bool:
    """原子写入最小心跳。失败不阻止 Worker 的受控导入状态机继续运行。"""
    target = path or heartbeat_path_from_environment()
    if target is None:
        return False
    try:
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.parent.chmod(0o700)
        timestamp = (now or datetime.now(UTC)).astimezone(UTC)
        payload = {
            "heartbeat_at": timestamp.isoformat(),
            "pid": os.getpid(),
            "schema_version": "v1",
        }
        temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        temporary.chmod(0o600)
        temporary.replace(target)
        target.chmod(0o600)
    except OSError:
        return False
    return True


def read_worker_heartbeat(
    *, now: datetime | None = None, path: Path | None = None
) -> WorkerHeartbeat | None:
    """读取并校验最小心跳；任何无效内容都只视为未验证。"""
    target = path or heartbeat_path_from_environment()
    if target is None:
        return None
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
        observed_at = datetime.fromisoformat(str(payload["heartbeat_at"]))
        process_id = int(payload["pid"])
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None
    if observed_at.tzinfo is None:
        return None
    normalized = observed_at.astimezone(UTC)
    if normalized > (now or datetime.now(UTC)).astimezone(UTC):
        return None
    if process_id <= 0:
        return None
    return WorkerHeartbeat(observed_at=normalized, process_id=process_id)


def worker_heartbeat_age_seconds(*, now: datetime | None = None) -> int | None:
    heartbeat = read_worker_heartbeat(now=now)
    if heartbeat is None:
        return None
    return max(
        0, int(((now or datetime.now(UTC)).astimezone(UTC) - heartbeat.observed_at).total_seconds())
    )


def start_worker_heartbeat() -> None:
    """在 Celery 主进程 ready 后启动一次轻量私有心跳线程。"""
    global _stop_event, _thread
    if os.getenv("QA_CORE_TESTING", "false").strip().lower() == "true":
        return
    if heartbeat_path_from_environment() is None:
        return
    with _thread_lock:
        if _thread is not None and _thread.is_alive():
            return
        _stop_event = threading.Event()
        write_worker_heartbeat()
        _thread = threading.Thread(
            target=_heartbeat_loop,
            args=(_stop_event,),
            name="qa-core-worker-heartbeat",
            daemon=True,
        )
        _thread.start()


def stop_worker_heartbeat() -> None:
    """停止当前进程的后台写入；保留最后时间供就绪端点判断是否过期。"""
    with _thread_lock:
        if _stop_event is not None:
            _stop_event.set()


def _heartbeat_loop(stop_event: threading.Event) -> None:
    while not stop_event.wait(heartbeat_interval_seconds()):
        write_worker_heartbeat()


def _bounded_seconds(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return min(max(value, minimum), maximum)
