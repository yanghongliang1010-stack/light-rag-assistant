"""从任意目录运行隔离的公开合成回归，不继承 Pilot 或模型配置。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Mapping

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = BACKEND_ROOT.parent
PUBLIC_TEST_SETTINGS = {
    "QA_CORE_ENV": "test",
    "QA_CORE_TESTING": "true",
    "QA_CORE_EXTERNAL_AI_ENABLED": "false",
    "QA_CORE_AGENT_RUNTIME": "qa_core",
    "QA_CORE_MULTI_AGENT_ENABLED": "false",
    "QA_CORE_MOCK_SYSTEM_ENABLED": "false",
    "QA_CORE_PILOT_MOCK_TOOLS_ENABLED": "false",
    "QA_CORE_CONVERSATION_CONTEXT_PERSISTENCE_ENABLED": "false",
    "QA_CORE_EXECUTION_RECORDING_ENABLED": "false",
    "QA_CORE_MULTI_AGENT_RECORDING_ENABLED": "false",
    "QA_CORE_PI_EXTERNAL_MODEL_ENABLED": "false",
    "QA_CORE_CATALOG_SOURCE": "bundled",
    "QA_CORE_KNOWLEDGE_RAG_ENABLED": "false",
    "RAG_PROVIDER": "local",
    "MODEL_PROVIDER": "disabled",
}
PRIVATE_CONFIGURATION_PREFIXES = (
    "QA_CORE_",
    "LLM_",
    "BAILIAN_",
    "DASHSCOPE_",
    "RAG_",
    "DEEPSEEK_",
    "OPENAI_",
    "ANTHROPIC_",
    "ARK_",
    "IMAGEIO_",
)


def public_test_environment(environment: Mapping[str, str]) -> dict[str, str]:
    clean = {
        name: value
        for name, value in environment.items()
        if not name.startswith(PRIVATE_CONFIGURATION_PREFIXES) and name != "MODEL_PROVIDER"
    }
    clean.update(PUBLIC_TEST_SETTINGS)
    return clean


def main() -> int:
    local_python = REPOSITORY_ROOT / ".venv/bin/python"
    python = str(local_python) if local_python.is_file() else sys.executable
    arguments = sys.argv[1:] or ["discover", "-s", "tests", "-q"]
    return subprocess.run(
        [python, "-m", "unittest", *arguments],
        cwd=BACKEND_ROOT,
        env=public_test_environment(os.environ),
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
