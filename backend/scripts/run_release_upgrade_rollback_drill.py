# =============================================================================
# QA Core 模块说明：backend/scripts/run_release_upgrade_rollback_drill.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
#!/usr/bin/env python3
"""在隔离 PostgreSQL 数据库演练发布快照、Alembic 升级与回滚。"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy.engine import URL, make_url

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.backup import (
    BackupError,
    backup_archive,
    database_dump_url,
    file_sha256,
    keychain_backup_key,
    pilot_backup_plan,
    private_file_mode,
)
from app.settings import load_dotenv
from scripts.run_isolated_restore_drill import _decrypt_to_private_temp, _maintenance_url, _run

RELEASE_DRILL_CONTRACT_VERSION = "qa-core-release-upgrade-rollback-v1"


def _target_sqlalchemy_url(database_url: str, target_name: str) -> str:
    parsed = make_url(database_url)
    return URL.create(
        drivername="postgresql+psycopg",
        username=parsed.username,
        password=parsed.password,
        host=parsed.host,
        port=parsed.port,
        database=target_name,
        query=parsed.query,
    ).render_as_string(hide_password=False)


def _git_output(*arguments: str) -> str:
    try:
        result = subprocess.run(
            ["git", *arguments],
            cwd=REPOSITORY_ROOT,
            check=True,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise BackupError("RELEASE_GIT_METADATA_UNAVAILABLE") from error
    return result.stdout.strip()


def _record_path(private_root: Path, drill_id: str) -> Path:
    directory = private_root / "release-drills" / drill_id
    directory.mkdir(parents=True, mode=0o700)
    directory.chmod(0o700)
    return directory / "release-drill-record.json"


def run_release_drill(backup_id: str) -> dict[str, object]:
    load_dotenv()
    plan = pilot_backup_plan(dict(os.environ), repository_root=REPOSITORY_ROOT)
    if _git_output("status", "--porcelain"):
        raise BackupError("RELEASE_WORKTREE_NOT_CLEAN")
    archive = backup_archive(plan, backup_id)
    key = keychain_backup_key(create_if_missing=False)
    baseline_revision = str(archive.manifest["database"]["migration_revision"])
    drill_id = f"release-drill-{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid4().hex[:12]}"
    record_path = _record_path(plan.private_root, drill_id)
    temporary_dump = record_path.parent / "database.dump.release-temporary"
    target_name = f"qa_core_release_drill_{secrets.token_hex(6)}"
    _, command_environment = database_dump_url(plan.database_url)
    maintenance_url = _maintenance_url(plan.database_url, "postgres")
    target_url = _maintenance_url(plan.database_url, target_name)
    target_sqlalchemy_url = _target_sqlalchemy_url(plan.database_url, target_name)
    psql_path = shutil.which("psql")
    if not psql_path:
        raise BackupError("POSTGRES_RESTORE_TOOL_MISSING")
    target_created = False
    verification: dict[str, object] = {}
    try:
        _decrypt_to_private_temp(archive.encrypted_database_dump, key, temporary_dump)
        _run(
            [
                psql_path,
                "--set",
                "ON_ERROR_STOP=1",
                f"--dbname={maintenance_url}",
                "--command",
                f"CREATE DATABASE {target_name} TEMPLATE template0",
            ],
            environment=command_environment,
            failure_code="RELEASE_DRILL_DATABASE_CREATE_FAILED",
        )
        target_created = True
        _run(
            [
                plan.pg_restore_path,
                "--no-owner",
                "--no-privileges",
                f"--dbname={target_url}",
                str(temporary_dump),
            ],
            environment=command_environment,
            failure_code="RELEASE_DRILL_BASELINE_RESTORE_FAILED",
        )
        restored_revision = _run(
            [
                psql_path,
                "--tuples-only",
                "--no-align",
                f"--dbname={target_url}",
                "--command",
                "SELECT version_num FROM alembic_version",
            ],
            environment=command_environment,
            failure_code="RELEASE_DRILL_BASELINE_VERIFICATION_FAILED",
        )
        if restored_revision != baseline_revision:
            raise BackupError("RELEASE_DRILL_BASELINE_REVISION_MISMATCH")
        drill_environment = dict(os.environ)
        drill_environment["QA_CORE_DATABASE_URL"] = target_sqlalchemy_url
        head_output = _run(
            [
                str(REPOSITORY_ROOT / ".venv" / "bin" / "python"),
                "-m",
                "alembic",
                "-c",
                str(REPOSITORY_ROOT / "alembic.ini"),
                "heads",
            ],
            environment=drill_environment,
            failure_code="RELEASE_DRILL_HEAD_RESOLUTION_FAILED",
        )
        target_revision = head_output.split()[0] if head_output else ""
        if not target_revision:
            raise BackupError("RELEASE_DRILL_HEAD_RESOLUTION_FAILED")
        _run(
            [
                str(REPOSITORY_ROOT / ".venv" / "bin" / "python"),
                "-m",
                "alembic",
                "-c",
                str(REPOSITORY_ROOT / "alembic.ini"),
                "upgrade",
                "head",
            ],
            environment=drill_environment,
            failure_code="RELEASE_DRILL_UPGRADE_FAILED",
        )
        upgraded_revision = _run(
            [
                psql_path,
                "--tuples-only",
                "--no-align",
                f"--dbname={target_url}",
                "--command",
                "SELECT version_num FROM alembic_version",
            ],
            environment=command_environment,
            failure_code="RELEASE_DRILL_UPGRADE_VERIFICATION_FAILED",
        )
        upgraded_schema = _run(
            [
                psql_path,
                "--tuples-only",
                "--no-align",
                f"--dbname={target_url}",
                "--command",
                "SELECT to_regclass('public.question_execution') IS NOT NULL",
            ],
            environment=command_environment,
            failure_code="RELEASE_DRILL_UPGRADE_VERIFICATION_FAILED",
        )
        if upgraded_revision != target_revision or upgraded_schema != "t":
            raise BackupError("RELEASE_DRILL_UPGRADE_VERIFICATION_FAILED")
        _run(
            [
                str(REPOSITORY_ROOT / ".venv" / "bin" / "python"),
                "-m",
                "alembic",
                "-c",
                str(REPOSITORY_ROOT / "alembic.ini"),
                "downgrade",
                baseline_revision,
            ],
            environment=drill_environment,
            failure_code="RELEASE_DRILL_ROLLBACK_FAILED",
        )
        rolled_back_revision = _run(
            [
                psql_path,
                "--tuples-only",
                "--no-align",
                f"--dbname={target_url}",
                "--command",
                "SELECT version_num FROM alembic_version",
            ],
            environment=command_environment,
            failure_code="RELEASE_DRILL_ROLLBACK_VERIFICATION_FAILED",
        )
        auth_schema = _run(
            [
                psql_path,
                "--tuples-only",
                "--no-align",
                f"--dbname={target_url}",
                "--command",
                "SELECT to_regclass('public.app_user') IS NOT NULL",
            ],
            environment=command_environment,
            failure_code="RELEASE_DRILL_ROLLBACK_VERIFICATION_FAILED",
        )
        released_schema_absent = _run(
            [
                psql_path,
                "--tuples-only",
                "--no-align",
                f"--dbname={target_url}",
                "--command",
                "SELECT to_regclass('public.question_execution') IS NULL",
            ],
            environment=command_environment,
            failure_code="RELEASE_DRILL_ROLLBACK_VERIFICATION_FAILED",
        )
        if (
            rolled_back_revision != baseline_revision
            or auth_schema != "t"
            or released_schema_absent != "t"
        ):
            raise BackupError("RELEASE_DRILL_ROLLBACK_VERIFICATION_FAILED")
        verification = {
            "baseline_restore_revision_matched": True,
            "upgrade_to_head_revision_matched": True,
            "upgrade_schema_present": True,
            "rollback_to_baseline_revision_matched": True,
            "baseline_auth_schema_retained": True,
            "release_only_schema_removed_after_rollback": True,
        }
    finally:
        temporary_dump.unlink(missing_ok=True)
        if target_created:
            _run(
                [
                    psql_path,
                    "--set",
                    "ON_ERROR_STOP=1",
                    f"--dbname={maintenance_url}",
                    "--command",
                    f"DROP DATABASE {target_name}",
                ],
                environment=command_environment,
                failure_code="RELEASE_DRILL_DATABASE_CLEANUP_FAILED",
            )
    record = {
        "release_drill_contract_version": RELEASE_DRILL_CONTRACT_VERSION,
        "drill_id": drill_id,
        "backup_id": backup_id,
        "release_id": f"local-{_git_output('rev-parse', 'HEAD')[:12]}",
        "git_commit": _git_output("rev-parse", "HEAD"),
        "requirements_lock_sha256": file_sha256(ROOT / "requirements.lock"),
        "baseline_migration_revision": baseline_revision,
        "target_migration_revision": target_revision,
        "rolled_back_migration_revision": baseline_revision,
        "result": "completed",
        "target": "new_isolated_postgresql_database_created_and_destroyed",
        "temporary_plaintext_dump_removed": True,
        "verification": verification,
        "secrets_included": False,
        "absolute_paths_included": False,
    }
    record_path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    private_file_mode(record_path)
    return {"drill_id": drill_id, "release_id": record["release_id"], "result": "completed"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="执行 QA Core 隔离发布、升级与回滚演练。")
    parser.add_argument("--environment", required=True, choices=["pilot"])
    parser.add_argument("--backup-id", required=True)
    parser.add_argument("--confirm-isolated-release-drill", action="store_true")
    arguments = parser.parse_args(argv)
    if arguments.environment != "pilot" or not arguments.confirm_isolated_release_drill:
        print("发布演练未执行：必须明确传入 --confirm-isolated-release-drill。", file=sys.stderr)
        return 2
    try:
        outcome = run_release_drill(arguments.backup_id)
    except BackupError as error:
        print(f"发布演练未完成：{error}", file=sys.stderr)
        return 2
    except Exception:
        print("发布演练未完成：RELEASE_DRILL_UNEXPECTED_FAILURE", file=sys.stderr)
        return 2
    print(json.dumps(outcome, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
