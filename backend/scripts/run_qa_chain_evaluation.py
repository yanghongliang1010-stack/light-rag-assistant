"""从任意目录启动不继承私有/模型配置的完整本地质量评测。"""

import os
import subprocess
import sys
from pathlib import Path

from run_public_tests import public_test_environment


def main():
    backend = Path(__file__).resolve().parents[1]
    repository = backend.parent
    python = repository / ".venv/bin/python"
    arguments = sys.argv[1:] or ["--output", str(repository / "docs/validation/qa-chain/latest")]
    mode = "evaluation.chain_report"
    if "--tcp" in arguments:
        arguments.remove("--tcp")
        mode = "evaluation.tcp_smoke"
    if "--output" in arguments:
        index = arguments.index("--output") + 1
        arguments[index] = str(Path(arguments[index]).resolve())
    return subprocess.run(
        [
            str(python) if python.is_file() else sys.executable,
            "-m",
            mode,
            *arguments,
        ],
        cwd=backend,
        env=public_test_environment(os.environ),
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
