# =============================================================================
# QA Core 模块说明：backend/scripts/run_pilot_postgres_trace_load.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
#!/usr/bin/env python3
"""有界 Pilot PostgreSQL 轨迹压力验证。

只使用仓库内公开合成 Mock 数据，以受控 Supervisor 调用本地只读工具；不调用
外部模型、不读取 Pilot 导入数据、不创建登录会话。验证并发写入运行轨迹与安全
会话承接状态能持续成功，运行后主动清除本次会话状态。
"""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CONCURRENCY = 6
SCENARIOS_PER_WORKER = 8
_SESSION_PREFIX = "postgres-trace-load-"


def main() -> int:
    _validate_environment()
    from app.memory import ConversationMemory
    from app.mock_system import pilot_mock_tools_from_environment
    from app.multi_agent_engine import FixedGraphExecutionEngine
    from app.multi_agent_recorder import SqlMultiAgentRunRecorder, recorder_from_environment
    from app.multi_agent_store import control_plane_from_environment
    from app.persistent_memory import repository_from_environment
    from app.supervisor_engine import SupervisorExecutionEngine
    from app.tool_registry import create_read_only_tool_registry

    services = pilot_mock_tools_from_environment()
    repository = repository_from_environment()
    recorder = recorder_from_environment()
    if services is None or repository is None or not isinstance(recorder, SqlMultiAgentRunRecorder):
        raise RuntimeError("PILOT_POSTGRES_TRACE_LOAD_CONFIGURATION_INVALID")
    memory = ConversationMemory(retain_recent_turns=True, context_repository=repository)
    registry = create_read_only_tool_registry(
        commerce=services.commerce,
        structured_metrics=services.retail_metrics,
        authorized_rag=services.authorized_rag,
        finance_metrics=services.domain_services.finance_metrics,
        crm_metrics=services.domain_services.crm_metrics,
        snapshot_services=services.domain_services.snapshot_services,
        product_performance=services.product_performance,
    )
    control_plane = control_plane_from_environment()
    fixed = FixedGraphExecutionEngine(
        control_plane=control_plane,
        structured_metrics=services.retail_metrics,
        authorized_rag=services.authorized_rag,
        memory=memory,
        run_recorder=recorder,
        finance_metrics=services.domain_services.finance_metrics,
        crm_metrics=services.domain_services.crm_metrics,
        snapshot_services=services.domain_services.snapshot_services,
    )
    supervisor = SupervisorExecutionEngine(
        control_plane=control_plane,
        fixed_engine=fixed,
        tool_registry=registry,
        memory=memory,
        recorder=recorder,
    )
    started = time.perf_counter()
    session_ids: list[str] = []
    try:
        with ThreadPoolExecutor(max_workers=CONCURRENCY) as executor:
            futures = [
                executor.submit(_run_worker, supervisor, memory, worker)
                for worker in range(CONCURRENCY)
            ]
            for future in as_completed(futures):
                session_ids.extend(future.result())
        run_sample = recorder.list_runs(limit=50)
        expected = CONCURRENCY * SCENARIOS_PER_WORKER * 2
        if len(session_ids) != CONCURRENCY * SCENARIOS_PER_WORKER or len(run_sample) < min(
            50, expected
        ):
            raise RuntimeError("PILOT_POSTGRES_TRACE_LOAD_INCOMPLETE")
        # 用新的 Memory 实例读取，模拟进程重启后的会话承接；不读取或保存正文。
        restored = ConversationMemory(
            retain_recent_turns=True, context_repository=repository
        ).context(session_ids[0])
        if (
            restored.entity_type != "product"
            or restored.entity_id != "P1001"
            or restored.active_intent != "product_analysis"
            or set(restored.tool_names) != {"get_product", "get_product_performance"}
        ):
            raise RuntimeError("PILOT_POSTGRES_CONTEXT_REHYDRATION_INVALID")
    finally:
        for session_id in session_ids:
            memory.clear(session_id)
    elapsed = time.perf_counter() - started
    print(
        json.dumps(
            {
                "success": True,
                "test_type": "bounded_pilot_postgresql_trace_load",
                "environment": "pilot/public_synthetic_mock",
                "concurrency": CONCURRENCY,
                "scenarios_completed": len(session_ids),
                "agent_runs_written": CONCURRENCY * SCENARIOS_PER_WORKER * 2,
                "elapsed_seconds": round(elapsed, 3),
                "throughput_scenarios_per_second": round(len(session_ids) / elapsed, 2),
                "limitations": [
                    "Does not call the external model; that has a separate one-turn smoke test.",
                    "Does not test browser rendering, login interaction, Redis/Celery throughput, or production capacity.",
                    "Only public synthetic Mock tool data and safe trace metadata are written.",
                ],
            },
            ensure_ascii=False,
        )
    )
    return 0


def _validate_environment() -> None:
    required = {
        "QA_CORE_ENV": "pilot",
        "QA_CORE_PILOT_MOCK_TOOLS_ENABLED": "true",
        "QA_CORE_MULTI_AGENT_ENABLED": "true",
        "QA_CORE_MULTI_AGENT_RECORDING_ENABLED": "true",
        "QA_CORE_CONVERSATION_CONTEXT_PERSISTENCE_ENABLED": "true",
        "QA_CORE_AGENT_RUNTIME": "supervisor",
        "QA_CORE_EXTERNAL_AI_ENABLED": "false",
    }
    invalid = [name for name, value in required.items() if os.getenv(name, "").lower() != value]
    if invalid:
        raise RuntimeError(f"PILOT_POSTGRES_TRACE_LOAD_ENVIRONMENT_INVALID:{','.join(invalid)}")


def _run_worker(supervisor, memory, worker: int) -> list[str]:
    session_ids: list[str] = []
    for index in range(SCENARIOS_PER_WORKER):
        session_id = f"{_SESSION_PREFIX}{worker}-{index}"
        first = supervisor.run(session_id=session_id, question="查询 P1001 商品信息")
        memory.record_execution_context(
            session_id,
            intent=first.result.decision.intent.value,
            resolved_question=first.result.resolved_question,
            tool_names=first.result.tool_names,
        )
        followup = supervisor.run(session_id=session_id, question="继续分析一下怎么卖得更好")
        memory.record_execution_context(
            session_id,
            intent=followup.result.decision.intent.value,
            resolved_question=followup.result.resolved_question,
            tool_names=followup.result.tool_names,
        )
        if (
            first.result.tool_name != "get_product"
            or followup.result.decision.intent.value != "product_analysis"
            or set(followup.result.tool_names) != {"get_product", "get_product_performance"}
        ):
            raise RuntimeError("PILOT_POSTGRES_TRACE_LOAD_RESPONSE_INVALID")
        session_ids.append(session_id)
    return session_ids


if __name__ == "__main__":
    raise SystemExit(main())
