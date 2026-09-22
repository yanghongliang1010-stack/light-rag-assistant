# =============================================================================
# QA Core 模块说明：backend/scripts/create_pilot_backup.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
#!/usr/bin/env python3
"""创建经 FileVault 验证的本机 Pilot PostgreSQL 与知识索引备份。"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.backup import (
    BackupError,
    database_dump_url,
    file_sha256,
    keychain_backup_key,
    pilot_backup_plan,
    private_file_mode,
)
from app.runtime_reliability import create_runtime_engine
from app.settings import load_dotenv

BACKUP_CONTRACT_VERSION = "qa-core-backup-v1"
MINIMUM_FREE_BYTES = 64 * 1024 * 1024
CRYPTO_SCRIPT = ROOT / "scripts" / "backup_crypto.mjs"


def database_metadata(database_url: str) -> tuple[str, int]:
    engine = create_runtime_engine(database_url)
    try:
        with engine.connect() as connection:
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
            byte_size = connection.execute(
                text("SELECT pg_database_size(current_database())")
            ).scalar_one()
    except Exception as error:
        raise BackupError("BACKUP_DATABASE_METADATA_UNAVAILABLE") from error
    finally:
        engine.dispose()
    return str(revision), int(byte_size)


def configured_index_size(index_root: Path | None) -> int:
    if index_root is None:
        return 0
    total = 0
    for item in index_root.rglob("*"):
        if item.is_symlink():
            raise BackupError("KNOWLEDGE_INDEX_SYMLINK_REJECTED")
        if item.is_file():
            total += item.stat().st_size
    return total


def run_command(command: list[str], *, environment: dict[str, str], failure_code: str) -> None:
    try:
        subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=300,
            env=environment,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise BackupError(failure_code) from error


def _key_pipe(key: str) -> tuple[int, int]:
    read_descriptor, write_descriptor = os.pipe()
    os.write(write_descriptor, key.encode("ascii"))
    os.close(write_descriptor)
    return read_descriptor, write_descriptor


def encrypt_database_dump(
    *,
    pg_dump_path: str,
    dump_url: str,
    environment: dict[str, str],
    key: str,
    destination: Path,
) -> None:
    """将 pg_dump 流直接转成 AES-GCM 密文，再流式验证密文可认证解密。"""
    encrypt_key_descriptor, _ = _key_pipe(key)
    try:
        with destination.open("wb") as handle:
            dump = subprocess.Popen(
                [
                    pg_dump_path,
                    "--format=custom",
                    "--no-owner",
                    "--no-privileges",
                    f"--dbname={dump_url}",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=environment,
            )
            assert dump.stdout is not None
            encryption = subprocess.Popen(
                ["node", str(CRYPTO_SCRIPT), "encrypt", "--key-fd", str(encrypt_key_descriptor)],
                stdin=dump.stdout,
                stdout=handle,
                stderr=subprocess.PIPE,
                pass_fds=(encrypt_key_descriptor,),
            )
            dump.stdout.close()
            _, dump_error = dump.communicate(timeout=300)
            _, encryption_error = encryption.communicate(timeout=300)
        if dump.returncode != 0 or encryption.returncode != 0:
            raise BackupError("BACKUP_DATABASE_ENCRYPTED_DUMP_FAILED")
        del dump_error, encryption_error
    except (OSError, subprocess.SubprocessError) as error:
        raise BackupError("BACKUP_DATABASE_ENCRYPTED_DUMP_FAILED") from error
    finally:
        os.close(encrypt_key_descriptor)

    validate_key_descriptor, _ = _key_pipe(key)
    try:
        decryption = subprocess.Popen(
            [
                "node",
                str(CRYPTO_SCRIPT),
                "decrypt",
                "--input",
                str(destination),
                "--key-fd",
                str(validate_key_descriptor),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            pass_fds=(validate_key_descriptor,),
        )
        _, decryption_error = decryption.communicate(timeout=300)
        if decryption.returncode != 0:
            raise BackupError("BACKUP_DATABASE_ENCRYPTED_ARCHIVE_VALIDATION_FAILED")
        del decryption_error
    except (OSError, subprocess.SubprocessError) as error:
        raise BackupError("BACKUP_DATABASE_ENCRYPTED_ARCHIVE_VALIDATION_FAILED") from error
    finally:
        os.close(validate_key_descriptor)


def create_backup() -> dict[str, object]:
    load_dotenv()
    plan = pilot_backup_plan(dict(os.environ), repository_root=REPOSITORY_ROOT)
    if plan.knowledge_index_root is not None:
        raise BackupError("ENCRYPTED_KNOWLEDGE_INDEX_BACKUP_NOT_IMPLEMENTED")
    revision, database_byte_size = database_metadata(plan.database_url)
    index_source_bytes = configured_index_size(plan.knowledge_index_root)
    available_bytes = shutil.disk_usage(plan.private_root).free
    required_free_bytes = max(
        MINIMUM_FREE_BYTES, database_byte_size * 2 + index_source_bytes * 2 + MINIMUM_FREE_BYTES
    )
    if available_bytes < required_free_bytes:
        raise BackupError("BACKUP_DISK_SPACE_INSUFFICIENT")

    backup_id = f"backup-{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid4().hex[:12]}"
    backup_directory = plan.backup_root / backup_id
    backup_directory.mkdir(parents=True, mode=0o700)
    backup_directory.chmod(0o700)
    encrypted_dump_path = backup_directory / "database.dump.aesgcm"
    try:
        dump_url, dump_environment = database_dump_url(plan.database_url)
        backup_key = keychain_backup_key(create_if_missing=True)
        encrypt_database_dump(
            pg_dump_path=plan.pg_dump_path,
            dump_url=dump_url,
            environment=dump_environment,
            key=backup_key,
            destination=encrypted_dump_path,
        )
        private_file_mode(encrypted_dump_path)
        index_record = {
            "status": "not_configured_no_authorized_index",
            "archive_created": False,
            "file_count": 0,
        }
        database_record = {
            "archive": encrypted_dump_path.name,
            "format": "postgres_custom_aes_256_gcm_stream",
            "byte_size": encrypted_dump_path.stat().st_size,
            "sha256": file_sha256(encrypted_dump_path),
            "migration_revision": revision,
            "database_size_bytes_before_dump": database_byte_size,
            "validation": "pg_dump_completed_and_aes_gcm_decrypt_stream_passed",
            "database_url_sha256": file_sha256_from_text(plan.database_url),
        }
        manifest = {
            "backup_contract_version": BACKUP_CONTRACT_VERSION,
            "backup_id": backup_id,
            "created_at": datetime.now(UTC).isoformat(),
            "result": "completed",
            "storage": {
                "directory_mode": "0700",
                "file_mode": "0600",
                "at_rest_encryption": "AES_256_GCM_keychain_managed",
                "keychain_service": "qa-core-backup-key-v1",
                "cloud_sync_used": False,
            },
            "database": database_record,
            "knowledge_index": index_record,
            "secrets_included": False,
            "absolute_paths_included": False,
        }
        manifest_path = backup_directory / "manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        private_file_mode(manifest_path)
    except Exception:
        encrypted_dump_path.unlink(missing_ok=True)
        raise
    return {
        "backup_id": backup_id,
        "result": "completed",
        "database_archive_created": True,
        "database_archive_validated": True,
        "knowledge_index_status": index_record["status"],
        "manifest_created": True,
    }


def file_sha256_from_text(value: str) -> str:
    import hashlib

    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="创建受控 QA Core Pilot 私有备份。")
    parser.add_argument("--environment", required=True, choices=["pilot"])
    parser.add_argument("--confirm-create-backup", action="store_true")
    arguments = parser.parse_args(argv)
    if arguments.environment != "pilot" or not arguments.confirm_create_backup:
        print("备份未创建：必须明确传入 --confirm-create-backup。", file=sys.stderr)
        return 2
    try:
        outcome = create_backup()
    except BackupError as error:
        print(f"备份未创建：{error}", file=sys.stderr)
        return 2
    except Exception:
        print("备份未创建：BACKUP_UNEXPECTED_FAILURE", file=sys.stderr)
        return 2
    print(json.dumps(outcome, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
