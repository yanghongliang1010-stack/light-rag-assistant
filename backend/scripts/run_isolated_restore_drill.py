# =============================================================================
# QA Core 模块说明：backend/scripts/run_isolated_restore_drill.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
#!/usr/bin/env python3
"""将明确的 AES-GCM Pilot 备份恢复到临时隔离 PostgreSQL 后立即清理。"""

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
    keychain_backup_key,
    pilot_backup_plan,
    private_file_mode,
)
from app.settings import load_dotenv

CRYPTO_SCRIPT = ROOT / "scripts" / "backup_crypto.mjs"
RESTORE_CONTRACT_VERSION = "qa-core-isolated-restore-v1"


def _key_pipe(key: str) -> int:
    read_descriptor, write_descriptor = os.pipe()
    os.write(write_descriptor, key.encode("ascii"))
    os.close(write_descriptor)
    return read_descriptor


def _run(command: list[str], *, environment: dict[str, str], failure_code: str) -> str:
    try:
        completed = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=300,
            env=environment,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise BackupError(failure_code) from error
    return completed.stdout.strip()


def _maintenance_url(database_url: str, database_name: str) -> str:
    parsed = make_url(database_url)
    return URL.create(
        drivername="postgresql",
        username=parsed.username,
        password=None,
        host=parsed.host,
        port=parsed.port,
        database=database_name,
        query=parsed.query,
    ).render_as_string(hide_password=False)


def _decrypt_to_private_temp(archive_path: Path, key: str, destination: Path) -> None:
    descriptor = _key_pipe(key)
    try:
        file_descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(file_descriptor, "wb") as handle:
            decryption = subprocess.run(
                [
                    "node",
                    str(CRYPTO_SCRIPT),
                    "decrypt",
                    "--input",
                    str(archive_path),
                    "--key-fd",
                    str(descriptor),
                ],
                check=False,
                stdout=handle,
                stderr=subprocess.PIPE,
                timeout=300,
                pass_fds=(descriptor,),
            )
        if decryption.returncode != 0:
            raise BackupError("RESTORE_DECRYPTION_FAILED")
    except (OSError, subprocess.SubprocessError) as error:
        raise BackupError("RESTORE_DECRYPTION_FAILED") from error
    finally:
        os.close(descriptor)


def _restore_record_path(private_root: Path, restore_id: str) -> Path:
    directory = private_root / "restore-exercises" / restore_id
    directory.mkdir(parents=True, mode=0o700)
    directory.chmod(0o700)
    return directory / "restore-record.json"


def run_restore_drill(backup_id: str) -> dict[str, object]:
    load_dotenv()
    plan = pilot_backup_plan(dict(os.environ), repository_root=REPOSITORY_ROOT)
    archive = backup_archive(plan, backup_id)
    key = keychain_backup_key(create_if_missing=False)
    restore_id = f"restore-{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid4().hex[:12]}"
    record_path = _restore_record_path(plan.private_root, restore_id)
    temporary_dump = record_path.parent / "database.dump.restore-temporary"
    target_name = f"qa_core_restore_{secrets.token_hex(6)}"
    _, command_environment = database_dump_url(plan.database_url)
    maintenance_url = _maintenance_url(plan.database_url, "postgres")
    target_url = _maintenance_url(plan.database_url, target_name)
    psql_path = shutil.which("psql")
    if not psql_path:
        raise BackupError("POSTGRES_RESTORE_TOOL_MISSING")
    target_created = False
    validation: dict[str, object] = {}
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
            failure_code="RESTORE_ISOLATED_DATABASE_CREATE_FAILED",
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
            failure_code="RESTORE_PG_RESTORE_FAILED",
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
            failure_code="RESTORE_MIGRATION_VERIFICATION_FAILED",
        )
        app_user_exists = _run(
            [
                psql_path,
                "--tuples-only",
                "--no-align",
                f"--dbname={target_url}",
                "--command",
                "SELECT to_regclass('public.app_user') IS NOT NULL",
            ],
            environment=command_environment,
            failure_code="RESTORE_SCHEMA_VERIFICATION_FAILED",
        )
        expected_revision = str(archive.manifest["database"]["migration_revision"])
        if restored_revision != expected_revision or app_user_exists != "t":
            raise BackupError("RESTORE_CONTENT_VERIFICATION_FAILED")
        validation = {
            "archive_sha256_matched": True,
            "aes_gcm_decryption_passed": True,
            "pg_restore_completed": True,
            "migration_revision_matched": True,
            "required_auth_schema_present": True,
        }
    finally:
        temporary_dump.unlink(missing_ok=True)
        if target_created:
            try:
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
                    failure_code="RESTORE_ISOLATED_DATABASE_CLEANUP_FAILED",
                )
            except BackupError:
                validation["isolated_database_cleanup"] = "failed"
                raise
    record = {
        "restore_contract_version": RESTORE_CONTRACT_VERSION,
        "restore_id": restore_id,
        "backup_id": backup_id,
        "started_and_finished_at": datetime.now(UTC).isoformat(),
        "result": "completed",
        "target": "new_isolated_postgresql_database_created_and_destroyed",
        "temporary_plaintext_dump_removed": True,
        "validation": validation,
        "secrets_included": False,
        "absolute_paths_included": False,
    }
    record_path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    private_file_mode(record_path)
    return {"restore_id": restore_id, "backup_id": backup_id, "result": "completed"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="在隔离数据库完成一次 QA Core 加密备份恢复演练。")
    parser.add_argument("--environment", required=True, choices=["pilot"])
    parser.add_argument("--backup-id", required=True)
    parser.add_argument("--confirm-isolated-restore", action="store_true")
    arguments = parser.parse_args(argv)
    if arguments.environment != "pilot" or not arguments.confirm_isolated_restore:
        print("恢复演练未执行：必须明确传入 --confirm-isolated-restore。", file=sys.stderr)
        return 2
    try:
        outcome = run_restore_drill(arguments.backup_id)
    except BackupError as error:
        print(f"恢复演练未完成：{error}", file=sys.stderr)
        return 2
    except Exception:
        print("恢复演练未完成：RESTORE_UNEXPECTED_FAILURE", file=sys.stderr)
        return 2
    print(json.dumps(outcome, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
