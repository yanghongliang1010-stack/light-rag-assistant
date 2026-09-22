# =============================================================================
# QA Core 模块说明：backend/app/backup.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""本机 Pilot 数据库与已授权知识索引的受控备份辅助函数。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import tarfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping

from sqlalchemy.engine import URL, make_url


class BackupError(RuntimeError):
    """备份前置条件或归档验证不满足时使用的受控错误。"""


KEYCHAIN_SERVICE = "qa-core-backup-key-v1"
KEYCHAIN_ACCOUNT = "qa-core-pilot-local"
BACKUP_ID_PATTERN = re.compile(r"backup-\d{8}T\d{6}Z-[0-9a-f]{12}")


@dataclass(frozen=True)
class PilotBackupPlan:
    private_root: Path
    backup_root: Path
    database_url: str
    pg_dump_path: str
    pg_restore_path: str
    knowledge_index_root: Path | None


@dataclass(frozen=True)
class BackupArchive:
    backup_id: str
    directory: Path
    encrypted_database_dump: Path
    manifest: dict[str, object]


def pilot_backup_plan(
    environment: Mapping[str, str],
    *,
    repository_root: Path,
    find_program: Callable[[str], str | None] = shutil.which,
) -> PilotBackupPlan:
    """读取而不连接数据库；拒绝非 Pilot、非回环或不受控的备份位置。"""
    if environment.get("QA_CORE_ENV", "").strip().lower() != "pilot":
        raise BackupError("BACKUP_REQUIRES_PILOT_ENVIRONMENT")
    if environment.get("QA_CORE_TESTING", "false").strip().lower() == "true":
        raise BackupError("BACKUP_FORBIDDEN_IN_TEST")
    private_value = environment.get("QA_CORE_PRIVATE_ROOT", "").strip()
    database_url = environment.get("QA_CORE_DATABASE_URL", "").strip()
    if not private_value or not database_url:
        raise BackupError("BACKUP_CONFIGURATION_MISSING")
    private_root = Path(private_value).expanduser().resolve()
    if not private_root.is_absolute() or not private_root.is_dir():
        raise BackupError("BACKUP_PRIVATE_ROOT_INVALID")
    try:
        private_root.relative_to(repository_root.resolve())
    except ValueError:
        pass
    else:
        raise BackupError("BACKUP_PRIVATE_ROOT_MUST_BE_OUTSIDE_REPOSITORY")

    parsed_url = make_url(database_url)
    if parsed_url.drivername != "postgresql+psycopg" or parsed_url.host not in {"127.0.0.1", "::1"}:
        raise BackupError("BACKUP_DATABASE_MUST_BE_LOOPBACK_POSTGRES")
    if not parsed_url.database:
        raise BackupError("BACKUP_DATABASE_NAME_MISSING")
    pg_dump_path, pg_restore_path = find_program("pg_dump"), find_program("pg_restore")
    if not pg_dump_path or not pg_restore_path:
        raise BackupError("POSTGRES_BACKUP_TOOL_MISSING")

    index_value = environment.get("QA_CORE_KNOWLEDGE_INDEX_ROOT", "").strip()
    knowledge_index_root = None
    if index_value:
        candidate = Path(index_value).expanduser().resolve()
        try:
            candidate.relative_to(private_root)
        except ValueError as error:
            raise BackupError("KNOWLEDGE_INDEX_OUTSIDE_PRIVATE_ROOT") from error
        if not candidate.is_dir() or candidate.is_symlink():
            raise BackupError("KNOWLEDGE_INDEX_ROOT_INVALID")
        knowledge_index_root = candidate

    return PilotBackupPlan(
        private_root=private_root,
        backup_root=private_root / "backups",
        database_url=database_url,
        pg_dump_path=pg_dump_path,
        pg_restore_path=pg_restore_path,
        knowledge_index_root=knowledge_index_root,
    )


def database_dump_url(database_url: str) -> tuple[str, dict[str, str]]:
    """把密码从命令行连接串移到仅本进程使用的 PGPASSWORD 环境变量。"""
    parsed_url = make_url(database_url)
    password = parsed_url.password
    safe_url = URL.create(
        drivername="postgresql",
        username=parsed_url.username,
        password=None,
        host=parsed_url.host,
        port=parsed_url.port,
        database=parsed_url.database,
        query=parsed_url.query,
    ).render_as_string(hide_password=False)
    environment = dict(os.environ)
    if password is not None:
        environment["PGPASSWORD"] = password
    return safe_url, environment


def keychain_backup_key(*, create_if_missing: bool) -> str:
    """读取（必要时首次创建）独立随机密钥；从不回显或写入文件。"""
    lookup = subprocess.run(
        ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", KEYCHAIN_ACCOUNT, "-w"],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    if lookup.returncode == 0:
        key = lookup.stdout.strip()
    elif create_if_missing:
        key = secrets.token_hex(32)
        try:
            subprocess.run(
                [
                    "security",
                    "add-generic-password",
                    "-U",
                    "-s",
                    KEYCHAIN_SERVICE,
                    "-a",
                    KEYCHAIN_ACCOUNT,
                    "-w",
                    key,
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=20,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise BackupError("BACKUP_KEYCHAIN_KEY_CREATION_FAILED") from error
    else:
        raise BackupError("BACKUP_KEYCHAIN_KEY_UNAVAILABLE")
    if len(key) != 64 or any(character not in "0123456789abcdef" for character in key.lower()):
        raise BackupError("BACKUP_KEYCHAIN_KEY_INVALID")
    return key


def backup_archive(plan: PilotBackupPlan, backup_id: str) -> BackupArchive:
    """验证明确备份 ID 的密文、清单与权限；不解密、不连接数据库。"""
    if not BACKUP_ID_PATTERN.fullmatch(backup_id):
        raise BackupError("BACKUP_ID_INVALID")
    directory = (plan.backup_root / backup_id).resolve()
    try:
        directory.relative_to(plan.backup_root.resolve())
    except ValueError as error:
        raise BackupError("BACKUP_DIRECTORY_REJECTED") from error
    manifest_path = directory / "manifest.json"
    if not directory.is_dir() or not manifest_path.is_file():
        raise BackupError("BACKUP_MANIFEST_MISSING")
    if directory.stat().st_mode & 0o077:
        raise BackupError("BACKUP_DIRECTORY_PERMISSION_INVALID")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise BackupError("BACKUP_MANIFEST_INVALID") from error
    database = manifest.get("database")
    if (
        not isinstance(database, dict)
        or manifest.get("backup_id") != backup_id
        or manifest.get("result") != "completed"
        or database.get("format") != "postgres_custom_aes_256_gcm_stream"
        or database.get("archive") != "database.dump.aesgcm"
    ):
        raise BackupError("BACKUP_MANIFEST_CONTRACT_INVALID")
    archive_path = directory / "database.dump.aesgcm"
    if not archive_path.is_file() or archive_path.stat().st_mode & 0o077:
        raise BackupError("BACKUP_ARCHIVE_PERMISSION_OR_FILE_INVALID")
    if database.get("sha256") != file_sha256(archive_path):
        raise BackupError("BACKUP_ARCHIVE_FINGERPRINT_MISMATCH")
    return BackupArchive(backup_id, directory, archive_path, manifest)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1_048_576), b""):
            digest.update(block)
    return digest.hexdigest()


def private_file_mode(path: Path, mode: int = 0o600) -> None:
    path.chmod(mode)


def knowledge_index_backup(backup_directory: Path, index_root: Path | None) -> dict[str, object]:
    """归档已配置索引；不配置时明确记录“无索引”，不伪造空副本。"""
    if index_root is None:
        return {
            "status": "not_configured_no_authorized_index",
            "archive_created": False,
            "file_count": 0,
        }
    root = index_root.resolve()
    if index_root.is_symlink() or not root.is_dir():
        raise BackupError("KNOWLEDGE_INDEX_ROOT_INVALID")
    archive_path = backup_directory / "knowledge-index.tar.gz"
    file_count = 0
    try:
        with tarfile.open(archive_path, mode="w:gz", dereference=False) as archive:
            for item in sorted(root.rglob("*")):
                if item.is_symlink():
                    raise BackupError("KNOWLEDGE_INDEX_SYMLINK_REJECTED")
                resolved_item = item.resolve()
                try:
                    relative = resolved_item.relative_to(root)
                except ValueError as error:
                    raise BackupError("KNOWLEDGE_INDEX_PATH_REJECTED") from error
                if item.is_dir():
                    archive.add(
                        item, arcname=f"knowledge-index/{relative.as_posix()}", recursive=False
                    )
                elif item.is_file():
                    archive.add(
                        item, arcname=f"knowledge-index/{relative.as_posix()}", recursive=False
                    )
                    file_count += 1
                else:
                    raise BackupError("KNOWLEDGE_INDEX_UNSUPPORTED_ENTRY")
    except Exception:
        archive_path.unlink(missing_ok=True)
        raise
    private_file_mode(archive_path)
    return {
        "status": "created",
        "archive_created": True,
        "archive": archive_path.name,
        "file_count": file_count,
        "byte_size": archive_path.stat().st_size,
        "sha256": file_sha256(archive_path),
    }
