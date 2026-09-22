# =============================================================================
# QA Core 模块说明：backend/tests/test_backup.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
from __future__ import annotations

import json
import os
import secrets
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from app.backup import (
    BackupError,
    backup_archive,
    database_dump_url,
    file_sha256,
    knowledge_index_backup,
    pilot_backup_plan,
)


class BackupContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.private_root = self.root / "private"
        self.private_root.mkdir()
        self.repository_root = self.root / "repo"
        self.repository_root.mkdir()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_pilot_plan_accepts_only_loopback_postgres_and_private_root(self) -> None:
        plan = pilot_backup_plan(
            self._environment(),
            repository_root=self.repository_root,
            find_program=lambda name: f"/tools/{name}",
        )

        self.assertEqual(plan.backup_root, (self.private_root / "backups").resolve())
        self.assertIsNone(plan.knowledge_index_root)

    def test_pilot_plan_allows_external_ai_configuration_but_rejects_repository_storage(
        self,
    ) -> None:
        external_ai = self._environment(QA_CORE_EXTERNAL_AI_ENABLED="true")
        plan = pilot_backup_plan(
            external_ai,
            repository_root=self.repository_root,
            find_program=lambda name: f"/tools/{name}",
        )
        self.assertEqual(plan.backup_root, (self.private_root / "backups").resolve())

        repository_storage = self._environment(QA_CORE_PRIVATE_ROOT=str(self.repository_root))
        with self.assertRaisesRegex(BackupError, "OUTSIDE_REPOSITORY"):
            pilot_backup_plan(repository_storage, repository_root=self.repository_root)

    def test_database_dump_url_uses_pgp_password_without_password_in_url(self) -> None:
        url, environment = database_dump_url(
            "postgresql+psycopg://backup_user:secret@127.0.0.1:55432/qa_core_pilot"
        )

        self.assertEqual(url, "postgresql://backup_user@127.0.0.1:55432/qa_core_pilot")
        self.assertEqual(environment["PGPASSWORD"], "secret")
        self.assertNotIn("secret", url)

    def test_knowledge_index_archive_contains_only_relative_entries(self) -> None:
        index_root = self.private_root / "knowledge-index"
        index_root.mkdir()
        (index_root / "index.json").write_text('{"public":"metadata"}', encoding="utf-8")
        backup_directory = self.private_root / "backups" / "backup-test"
        backup_directory.mkdir(parents=True)

        record = knowledge_index_backup(backup_directory, index_root)

        self.assertEqual(record["status"], "created")
        self.assertEqual(record["file_count"], 1)
        with tarfile.open(backup_directory / "knowledge-index.tar.gz", "r:gz") as archive:
            self.assertEqual(archive.getnames(), ["knowledge-index/index.json"])

    def test_knowledge_index_rejects_symlink(self) -> None:
        index_root = self.private_root / "knowledge-index"
        index_root.mkdir()
        source = self.private_root / "source.txt"
        source.write_text("private", encoding="utf-8")
        os.symlink(source, index_root / "linked.txt")
        backup_directory = self.private_root / "backups" / "backup-test"
        backup_directory.mkdir(parents=True)

        with self.assertRaisesRegex(BackupError, "SYMLINK"):
            knowledge_index_backup(backup_directory, index_root)
        self.assertFalse((backup_directory / "knowledge-index.tar.gz").exists())

    def test_node_crypto_round_trip_uses_authenticated_aes_gcm(self) -> None:
        key = secrets.token_hex(32)
        encrypted = self._run_crypto("encrypt", key, b"private backup bytes")
        encrypted_path = self.root / "database.dump.aesgcm"
        encrypted_path.write_bytes(encrypted)

        decrypted = self._run_crypto("decrypt", key, input_path=encrypted_path)

        self.assertEqual(decrypted, b"private backup bytes")
        altered = bytearray(encrypted)
        altered[-1] ^= 1
        encrypted_path.write_bytes(altered)
        with self.assertRaises(subprocess.CalledProcessError):
            self._run_crypto("decrypt", key, input_path=encrypted_path)

    def test_backup_archive_requires_matching_manifest_sha_and_private_permissions(self) -> None:
        backup_id = "backup-20260824T114441Z-ec431f75e814"
        directory = self.private_root / "backups" / backup_id
        directory.mkdir(parents=True)
        directory.chmod(0o700)
        encrypted = directory / "database.dump.aesgcm"
        encrypted.write_bytes(b"ciphertext")
        encrypted.chmod(0o600)
        manifest = {
            "backup_id": backup_id,
            "result": "completed",
            "database": {
                "format": "postgres_custom_aes_256_gcm_stream",
                "archive": "database.dump.aesgcm",
                "sha256": file_sha256(encrypted),
            },
        }
        (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (directory / "manifest.json").chmod(0o600)
        plan = pilot_backup_plan(
            self._environment(),
            repository_root=self.repository_root,
            find_program=lambda name: f"/tools/{name}",
        )

        archive = backup_archive(plan, backup_id)

        self.assertEqual(archive.encrypted_database_dump, encrypted.resolve())
        encrypted.write_bytes(b"altered")
        with self.assertRaisesRegex(BackupError, "FINGERPRINT"):
            backup_archive(plan, backup_id)

    def _environment(self, **overrides: str) -> dict[str, str]:
        return {
            "QA_CORE_ENV": "pilot",
            "QA_CORE_TESTING": "false",
            "QA_CORE_EXTERNAL_AI_ENABLED": "false",
            "QA_CORE_PRIVATE_ROOT": str(self.private_root),
            "QA_CORE_DATABASE_URL": "postgresql+psycopg://backup@127.0.0.1:55432/qa_core_pilot",
            **overrides,
        }

    def _run_crypto(
        self, mode: str, key: str, payload: bytes = b"", input_path: Path | None = None
    ) -> bytes:
        read_descriptor, write_descriptor = os.pipe()
        os.write(write_descriptor, key.encode("ascii"))
        os.close(write_descriptor)
        arguments = [
            "node",
            str(Path(__file__).resolve().parents[1] / "scripts" / "backup_crypto.mjs"),
            mode,
            "--key-fd",
            str(read_descriptor),
        ]
        if input_path is not None:
            arguments.extend(["--input", str(input_path)])
        try:
            result = subprocess.run(
                arguments,
                input=payload,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
                pass_fds=(read_descriptor,),
            )
        finally:
            os.close(read_descriptor)
        return result.stdout


if __name__ == "__main__":
    unittest.main()
