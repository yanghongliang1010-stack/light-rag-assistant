# =============================================================================
# QA Core 模块说明：backend/app/celery_worker.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Celery Worker 入口；消息参数只允许内部 task_id。"""

from __future__ import annotations

import os

from celery import Celery
from celery.signals import worker_ready, worker_shutdown

from app.import_admission import INGEST_QUEUE_NAME, INGEST_TASK_NAME
from app.ingestion_worker import service_from_environment
from app.runtime_reliability import configure_celery_reliability
from app.settings import load_dotenv
from app.worker_heartbeat import start_worker_heartbeat, stop_worker_heartbeat

load_dotenv()
celery_app = Celery("qa_core", broker=os.getenv("QA_CORE_REDIS_URL", "") or None)
configure_celery_reliability(celery_app)


@worker_ready.connect
def record_worker_ready(**_: object) -> None:
    """仅在 Celery 主进程确认 ready 后开始写入私有存活心跳。"""
    start_worker_heartbeat()


@worker_shutdown.connect
def stop_worker_heartbeat_on_shutdown(**_: object) -> None:
    stop_worker_heartbeat()


@celery_app.task(name=INGEST_TASK_NAME)
def ingest_and_publish(task_id: str) -> dict[str, str | None]:
    result = service_from_environment().run(task_id)
    if result.retry_task_id is not None:
        try:
            celery_app.send_task(
                INGEST_TASK_NAME,
                args=[result.retry_task_id],
                kwargs={},
                queue=INGEST_QUEUE_NAME,
                countdown=10,
            )
        except Exception:
            # 新尝试已由数据库记录为 pending；broker 恢复后只能投递该 task_id。
            pass
    return {
        "task_id": result.task_id,
        "state": result.state,
        "candidate_data_version_id": result.candidate_data_version_id,
        "index_result": result.index_result,
        "cache_cleanup_state": result.cache_cleanup_state,
        "retry_task_id": result.retry_task_id,
    }
