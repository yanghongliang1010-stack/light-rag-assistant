"""Agent/Workflow 定义的 PostgreSQL 持久化：草稿/发布版本与乐观并发。"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.engine import Engine

from app import import_models  # noqa: F401
from app.import_models import agent_definition, workflow_definition
from app.multi_agent_control_plane import (
    DOMAIN_RETAIL_OPS,
    AgentDefinition,
    AgentRole,
    DefinitionState,
    Intent,
    LocalMultiAgentControlPlane,
    ModelPolicy,
    WorkflowDefinition,
    WorkflowStepDefinition,
    build_default_control_plane,
)
from app.runtime_reliability import create_runtime_engine
from app.settings import load_dotenv

REGISTRY_STORAGE_CONTRACT = "multi-agent-registry-storage-v1"


class MultiAgentStoreError(RuntimeError):
    """持久化合同违反时的稳定内部错误。"""


class MultiAgentDefinitionStore:
    """版本化定义存储；同键同版本唯一，行级乐观并发，发布不可回退覆盖。"""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def ensure_seeded(self) -> None:
        """增量补齐默认定义中缺失的 (key, version) 行（幂等，绝不覆盖）。"""
        self.seed_missing_defaults()

    def seed_missing_defaults(self) -> int:
        """把默认控制面里缺失的 Agent/工作流行补进注册表，返回插入行数。

        只按 (key, version) 判断缺失：已存在行（含旧版默认定义、已发布
        registered 状态、自定义版本）一律不动，保证已 seed 的 Pilot 库
        在新增域定义后只需补齐新键而不回退既有发布。
        """
        plane = build_default_control_plane()
        inserted = 0
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            existing_agents = set(
                connection.execute(
                    select(agent_definition.c.agent_key, agent_definition.c.version)
                ).all()
            )
            for agent in plane.list_agents():
                if (agent.agent_key, agent.version) in existing_agents:
                    continue
                connection.execute(agent_definition.insert().values(**_agent_to_row(agent, now)))
                inserted += 1
            existing_workflows = set(
                connection.execute(
                    select(workflow_definition.c.workflow_key, workflow_definition.c.version)
                ).all()
            )
            for workflow in plane.list_workflows():
                if (workflow.workflow_key, workflow.version) in existing_workflows:
                    continue
                connection.execute(
                    workflow_definition.insert().values(**_workflow_to_row(workflow, now))
                )
                inserted += 1
        return inserted

    def list_agents(self) -> tuple[AgentDefinition, ...]:
        rows = self._select_current(agent_definition)
        return tuple(_agent_from_row(row) for row in rows)

    def list_workflows(self) -> tuple[WorkflowDefinition, ...]:
        rows = self._select_current(workflow_definition)
        return tuple(_workflow_from_row(row) for row in rows)

    def control_plane(self) -> LocalMultiAgentControlPlane:
        """从当前定义重建受控注册表；校验失败时拒绝装载而非静默跳过。"""
        return LocalMultiAgentControlPlane(
            agents=self.list_agents(),
            workflows=self.list_workflows(),
        )

    def create_agent_draft(self, agent: AgentDefinition) -> None:
        """登记新 Agent 版本（Agent 一律为 registered 只读定义）。"""
        self._insert_definition(
            agent_definition,
            _agent_to_row(agent, datetime.now(UTC)),
            constraint="AGENT_KEY_VERSION_EXISTS",
        )

    def create_workflow_draft(self, workflow: WorkflowDefinition) -> None:
        """登记新的工作流草稿版本；同键同版本不允许重复。"""
        if workflow.state is not DefinitionState.DRAFT:
            raise MultiAgentStoreError("WORKFLOW_DRAFT_STATE_REQUIRED")
        self._insert_definition(
            workflow_definition,
            _workflow_to_row(workflow, datetime.now(UTC)),
            constraint="WORKFLOW_KEY_VERSION_EXISTS",
        )

    def publish_workflow(self, *, workflow_key: str) -> str:
        """把该键最新草稿发布为 registered。

        服务端读取最新版本后原子发布；调用方如需并发控制应使用
        `publish_workflow_version` 携带读取到的版本号。
        """
        with self.engine.begin() as connection:
            row = (
                connection.execute(
                    select(workflow_definition)
                    .where(workflow_definition.c.workflow_key == workflow_key)
                    .order_by(workflow_definition.c.created_at.desc())
                    .limit(1)
                )
                .mappings()
                .first()
            )
            if row is None:
                raise MultiAgentStoreError("WORKFLOW_NOT_FOUND")
            if row["state"] != DefinitionState.DRAFT.value:
                raise MultiAgentStoreError("WORKFLOW_ALREADY_REGISTERED")
            return self._promote(connection, row)

    def publish_workflow_version(self, *, workflow_key: str, expected_row_version: int) -> str:
        """携带读取版本发布；版本已变化时拒绝，防止覆盖他人发布。"""
        with self.engine.begin() as connection:
            row = (
                connection.execute(
                    select(workflow_definition)
                    .where(workflow_definition.c.workflow_key == workflow_key)
                    .order_by(workflow_definition.c.created_at.desc())
                    .limit(1)
                )
                .mappings()
                .first()
            )
            if row is None:
                raise MultiAgentStoreError("WORKFLOW_NOT_FOUND")
            if row["state"] != DefinitionState.DRAFT.value:
                raise MultiAgentStoreError("WORKFLOW_ALREADY_REGISTERED")
            if int(row["row_version"]) != expected_row_version:
                raise MultiAgentStoreError("OPTIMISTIC_CONFLICT")
            return self._promote(connection, row)

    @staticmethod
    def _promote(connection, row: dict) -> str:
        updated = connection.execute(
            workflow_definition.update()
            .where(
                workflow_definition.c.definition_id == row["definition_id"],
                workflow_definition.c.row_version == row["row_version"],
            )
            .values(state=DefinitionState.REGISTERED.value, row_version=row["row_version"] + 1)
        )
        if updated.rowcount != 1:
            raise MultiAgentStoreError("OPTIMISTIC_CONFLICT")
        return str(row["definition_id"])

    def _insert_definition(self, table, values: dict, *, constraint: str) -> None:
        try:
            with self.engine.begin() as connection:
                connection.execute(table.insert().values(**values))
        except Exception as error:
            if "UNIQUE" in str(error).upper() or "IntegrityError" in type(error).__name__:
                raise MultiAgentStoreError(constraint) from error
            raise

    def _select_current(self, table) -> list[dict]:
        """每个键只返回一份：registered 优先，否则最新草稿。"""
        with self.engine.connect() as connection:
            rows = (
                connection.execute(select(table).order_by(table.c.updated_at.desc()))
                .mappings()
                .all()
            )
        best: dict[str, dict] = {}
        for row in rows:
            key = row["agent_key"] if table is agent_definition else row["workflow_key"]
            current = best.get(key)
            if current is None:
                best[key] = row
                continue
            if row["state"] == "registered" and current["state"] != "registered":
                best[key] = row
        return list(best.values())


def _agent_to_row(agent: AgentDefinition, now: datetime) -> dict:
    return {
        "definition_id": str(uuid4()),
        "domain": agent.domain,
        "agent_key": agent.agent_key,
        "display_name": agent.display_name,
        "description": agent.description,
        "role": agent.role.value,
        "version": agent.version,
        "state": agent.state.value,
        "tool_names": list(agent.tool_names),
        "model_policy": agent.model_policy.value,
        "can_delegate": agent.can_delegate,
        "can_write": agent.can_write,
        "row_version": 1,
        "created_at": now,
        "updated_at": now,
    }


def _workflow_to_row(workflow: WorkflowDefinition, now: datetime) -> dict:
    return {
        "definition_id": str(uuid4()),
        "domain": workflow.domain,
        "workflow_key": workflow.workflow_key,
        "display_name": workflow.display_name,
        "description": workflow.description,
        "version": workflow.version,
        "state": workflow.state.value,
        "route_intents": [intent.value for intent in workflow.route_intents],
        "steps": [
            {
                "step_key": step.step_key,
                "agent_key": step.agent_key,
                "depends_on": list(step.depends_on),
                "required": step.required,
                "timeout_ms": step.timeout_ms,
            }
            for step in workflow.steps
        ],
        "execution_mode": workflow.execution_mode,
        "row_version": 1,
        "created_at": now,
        "updated_at": now,
    }


def _agent_from_row(row: dict) -> AgentDefinition:
    return AgentDefinition(
        agent_key=str(row["agent_key"]),
        display_name=str(row["display_name"]),
        description=str(row["description"]),
        role=AgentRole(str(row["role"])),
        version=str(row["version"]),
        state=DefinitionState(str(row["state"])),
        domain=str(row.get("domain") or DOMAIN_RETAIL_OPS),
        tool_names=tuple(str(name) for name in (row["tool_names"] or [])),
        model_policy=ModelPolicy(str(row["model_policy"])),
        can_delegate=bool(row["can_delegate"]),
        can_write=bool(row["can_write"]),
    )


def _workflow_from_row(row: dict) -> WorkflowDefinition:
    return WorkflowDefinition(
        workflow_key=str(row["workflow_key"]),
        display_name=str(row["display_name"]),
        description=str(row["description"]),
        version=str(row["version"]),
        state=DefinitionState(str(row["state"])),
        route_intents=tuple(Intent(intent) for intent in (row["route_intents"] or [])),
        domain=str(row.get("domain") or DOMAIN_RETAIL_OPS),
        steps=tuple(
            WorkflowStepDefinition(
                step_key=str(step["step_key"]),
                agent_key=str(step["agent_key"]),
                depends_on=tuple(str(item) for item in step.get("depends_on", [])),
                required=bool(step.get("required", True)),
                timeout_ms=int(step.get("timeout_ms", 3_000)),
            )
            for step in (row["steps"] or [])
        ),
        execution_mode=str(row["execution_mode"]),
    )


def store_from_environment() -> MultiAgentDefinitionStore | None:
    """返回保留连接的定义存储（seed 后）；测试或无数据库时返回 None。"""
    load_dotenv()
    if os.getenv("QA_CORE_TESTING", "").strip().lower() == "true":
        return None
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    if not database_url:
        return None
    store = MultiAgentDefinitionStore(create_runtime_engine(database_url))
    store.ensure_seeded()
    return store


def control_plane_from_environment() -> LocalMultiAgentControlPlane:
    """配置了数据库时从持久化定义装载控制面；否则回退代码默认注册表。

    测试环境与无数据库环境都回退代码默认注册表，避免测试进程接触 Pilot 库。
    """
    load_dotenv()
    if os.getenv("QA_CORE_TESTING", "").strip().lower() == "true":
        return build_default_control_plane()
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    if not database_url:
        return build_default_control_plane()
    engine = create_runtime_engine(database_url)
    store = MultiAgentDefinitionStore(engine)
    try:
        store.ensure_seeded()
        return store.control_plane()
    finally:
        engine.dispose()
