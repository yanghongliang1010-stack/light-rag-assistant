# =============================================================================
# QA Core 模块说明：backend/benchmarks/run_small_scale_capacity.py
# 模块职责：执行固定公开样本的性能或稳定性回归。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""小规模公开合成导入容量测试；不读取业务数据，也不调用网络或模型。"""

from __future__ import annotations

import csv
import hashlib
import json
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, func, select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import (
    execution_records,  # noqa: F401 - register shared execution FK before metadata.create_all
)
from app.auth_bootstrap import AUTH_FOUNDATION_REVISION, app_user, metadata
from app.import_models import (
    data_version,
    import_batch,
    import_file,
    import_task,
    order_detail_fact,
    product_snapshot,
)
from app.ingestion_worker import IngestionWorker

RESULT_PATH = ROOT / "benchmarks" / "results" / "small_scale_capacity_latest.json"
PRODUCT_COUNT = 250
ORDER_DETAIL_COUNT = 5_000
MEASURED_RUNS = 3
SYNTHETIC_NOW = datetime(2026, 8, 24, tzinfo=UTC)
SYNTHETIC_USER_ID = "00000000-0000-4000-8000-000000000901"
SOURCE_SYSTEM = "public-synthetic-capacity"

PRODUCT_HEADERS = [
    "product_id",
    "product_name",
    "category_name",
    "listed_price",
    "product_status",
    "department_name",
]
ORDER_HEADERS = [
    "order_detail_id",
    "order_id",
    "ordered_at",
    "product_id",
    "item_quantity",
    "original_unit_price",
    "gross_sales_amount",
    "discount_amount",
    "recorded_sales_amount",
    "recorded_profit_amount",
    "order_status",
]


def percentile(values: list[float], ratio: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round((len(ordered) - 1) * ratio)))
    return ordered[index]


def _command_output(*command: str) -> str | None:
    try:
        value = subprocess.run(command, check=True, capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return None
    output = value.stdout.strip()
    return output or None


def machine_snapshot() -> dict[str, object]:
    memory_bytes = _command_output("sysctl", "-n", "hw.memsize")
    cpu_count = _command_output("sysctl", "-n", "hw.ncpu")
    return {
        "os": platform.platform(aliased=True),
        "machine_model": _command_output("sysctl", "-n", "hw.model"),
        "logical_cpu_count": int(cpu_count) if cpu_count and cpu_count.isdigit() else None,
        "memory_gib": round(int(memory_bytes) / 1024**3, 2)
        if memory_bytes and memory_bytes.isdigit()
        else None,
        "python_version": platform.python_version(),
        "hostname_recorded": False,
        "serial_number_recorded": False,
    }


def write_csv(path: Path, headers: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def synthetic_product_rows() -> list[list[str]]:
    rows: list[list[str]] = []
    for index in range(1, PRODUCT_COUNT + 1):
        price = 20 + index % 80
        rows.append(
            [
                f"CAP-P{index:04d}",
                f"公开合成商品-{index:04d}",
                f"公开分类-{index % 8}",
                f"{price}.00",
                "在售",
                "公开合成部门",
            ]
        )
    return rows


def synthetic_order_rows() -> list[list[str]]:
    rows: list[list[str]] = []
    for index in range(1, ORDER_DETAIL_COUNT + 1):
        product_index = (index - 1) % PRODUCT_COUNT + 1
        quantity = index % 3 + 1
        unit_price = 20 + product_index % 80
        gross_sales = quantity * unit_price
        discount = 1 if index % 5 == 0 else 0
        recorded_sales = gross_sales - discount
        profit = recorded_sales * 0.3
        rows.append(
            [
                f"CAP-L{index:06d}",
                f"CAP-O{index:06d}",
                f"2026-01-{index % 28 + 1:02d}T10:00:00+08:00",
                f"CAP-P{product_index:04d}",
                str(quantity),
                f"{unit_price}.00",
                f"{gross_sales}.00",
                f"{discount}.00",
                f"{recorded_sales}.00",
                f"{profit:.2f}",
                "已完成",
            ]
        )
    return rows


def seed_database(engine) -> None:
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO alembic_version (version_num) VALUES (?)", (AUTH_FOUNDATION_REVISION,)
        )
        connection.execute(
            app_user.insert().values(
                user_id=SYNTHETIC_USER_ID,
                login_name="synthetic.capacity",
                password_hash="public-synthetic-not-a-password",
                account_state="active",
                failed_login_count=0,
                locked_until=None,
                created_at=SYNTHETIC_NOW,
                disabled_at=None,
            )
        )


def seed_pending_import(engine, incoming: Path, product_path: Path, order_path: Path) -> str:
    batch_id, task_id = str(uuid4()), str(uuid4())
    manifest_fingerprint = hashlib.sha256(task_id.encode("utf-8")).hexdigest()
    with engine.begin() as connection:
        connection.execute(
            import_batch.insert().values(
                batch_id=batch_id,
                submitted_by_user_id=SYNTHETIC_USER_ID,
                batch_type="HISTORICAL_FULL",
                source_system=SOURCE_SYSTEM,
                source_export_id=f"capacity-{task_id}",
                schema_version="qa-core-public-example-v1",
                idempotency_key=manifest_fingerprint,
                source_exported_at=None,
                received_at=SYNTHETIC_NOW,
                time_basis="SYNTHETIC",
                timezone="Asia/Shanghai",
                currency="CNY",
                session_mode="NO_SESSION",
                business_date_start=None,
                business_date_end=None,
                complete_snapshot=True,
                previous_cursor=None,
                current_cursor=None,
                authorization_scope_ref="public-capacity-test-only",
                created_at=SYNTHETIC_NOW,
                updated_at=SYNTHETIC_NOW,
            )
        )
        connection.execute(
            import_file.insert(),
            [
                file_values(batch_id, "PRODUCT_MASTER", product_path),
                file_values(batch_id, "ORDER_DETAIL", order_path),
            ],
        )
        connection.execute(
            import_task.insert().values(
                task_id=task_id,
                correlation_id=str(uuid4()),
                batch_id=batch_id,
                attempt_no=1,
                recovered_from_task_id=None,
                manifest_fingerprint=manifest_fingerprint,
                task_type="INGEST_AND_PUBLISH",
                state="pending",
                created_at=SYNTHETIC_NOW,
                state_changed_at=SYNTHETIC_NOW,
                claimed_at=None,
                finished_at=None,
                failed_from_state=None,
                failure_code=None,
                created_by_user_id=SYNTHETIC_USER_ID,
            )
        )
    return task_id


def file_values(batch_id: str, entity_kind: str, path: Path) -> dict[str, object]:
    return {
        "import_file_id": str(uuid4()),
        "batch_id": batch_id,
        "entity_kind": entity_kind,
        "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "storage_key": f"incoming/{path.name}",
        "storage_state": "incoming",
        "quarantined_at": None,
        "byte_size": path.stat().st_size,
        "created_at": SYNTHETIC_NOW,
    }


def run_once(product_rows: list[list[str]], order_rows: list[list[str]]) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="qa-core-public-capacity-") as directory:
        root = Path(directory)
        private_root = root / "private"
        incoming = private_root / "incoming"
        incoming.mkdir(parents=True)
        product_path = incoming / "products.csv"
        order_path = incoming / "orders.csv"
        write_csv(product_path, PRODUCT_HEADERS, product_rows)
        write_csv(order_path, ORDER_HEADERS, order_rows)
        engine = create_engine(f"sqlite:///{root / 'capacity.sqlite3'}")
        seed_database(engine)
        task_id = seed_pending_import(engine, incoming, product_path, order_path)

        started = time.perf_counter()
        outcome = IngestionWorker(engine, private_root).run(task_id, now=SYNTHETIC_NOW)
        elapsed_ms = (time.perf_counter() - started) * 1000
        with engine.connect() as connection:
            task_state = connection.execute(
                select(import_task.c.state).where(import_task.c.task_id == task_id)
            ).scalar_one()
            published_versions = connection.scalar(
                select(func.count())
                .select_from(data_version)
                .where(data_version.c.visibility_state == "published")
            )
            product_snapshots = connection.scalar(
                select(func.count()).select_from(product_snapshot)
            )
            order_facts = connection.scalar(select(func.count()).select_from(order_detail_fact))
        if outcome.state != "completed" or task_state != "completed":
            raise RuntimeError("受控容量导入未完成")
        if (
            published_versions != 1
            or product_snapshots != PRODUCT_COUNT
            or order_facts != ORDER_DETAIL_COUNT
        ):
            raise RuntimeError("受控容量导入结果计数不符合预期")
        return {
            "latency_ms": round(elapsed_ms, 2),
            "published_versions": published_versions,
            "product_snapshot_count": product_snapshots,
            "order_detail_fact_count": order_facts,
            "input_bytes": product_path.stat().st_size + order_path.stat().st_size,
        }


def main() -> None:
    product_rows = synthetic_product_rows()
    order_rows = synthetic_order_rows()
    runs = [run_once(product_rows, order_rows) for _ in range(MEASURED_RUNS)]
    latencies = [float(run["latency_ms"]) for run in runs]
    input_bytes = int(runs[0]["input_bytes"])
    total_rows = PRODUCT_COUNT + ORDER_DETAIL_COUNT
    result = {
        "benchmark_type": "small_scale_public_synthetic_import_capacity",
        "measured_at": datetime.now(UTC).isoformat(),
        "machine": machine_snapshot(),
        "scope": {
            "database": "temporary local SQLite",
            "worker": "IngestionWorker direct invocation",
            "queue": "not used",
            "network_called": False,
            "external_model_called": False,
            "real_data_read": False,
            "temporary_files_cleaned_after_each_run": True,
        },
        "synthetic_data": {
            "dataset": "public-handcrafted-capacity-v1",
            "product_rows_per_run": PRODUCT_COUNT,
            "order_detail_rows_per_run": ORDER_DETAIL_COUNT,
            "total_input_rows_per_run": total_rows,
            "input_bytes_per_run": input_bytes,
            "contains_real_business_identifiers": False,
        },
        "runs": runs,
        "latency_ms": {
            "sample_count": MEASURED_RUNS,
            "min": round(min(latencies), 2),
            "mean": round(statistics.mean(latencies), 2),
            "p50": round(percentile(latencies, 0.5), 2),
            "p95": round(percentile(latencies, 0.95), 2),
            "p99": round(percentile(latencies, 0.99), 2),
            "max": round(max(latencies), 2),
        },
        "throughput": {
            "unit": "input_rows_per_second",
            "mean": round(total_rows / (statistics.mean(latencies) / 1000), 2),
            "slowest_run": round(total_rows / (max(latencies) / 1000), 2),
        },
        "disclaimer": (
            "这是 3 次单进程、临时 SQLite、公开合成 CSV 的小规模导入测量；"
            "不包含 HTTP、Redis、Celery、PostgreSQL、知识索引、模型调用、浏览器或并发用户，"
            "不能表述为生产并发容量、端到端吞吐、SLA 或真实业务数据结论。"
        ),
    }
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
