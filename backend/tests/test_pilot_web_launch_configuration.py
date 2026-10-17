# =============================================================================
# QA Core 模块说明：backend/tests/test_pilot_web_launch_configuration.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = BACKEND_ROOT.parent


class PilotWebLaunchConfigurationTests(unittest.TestCase):
    def test_core_services_use_interactive_priority_and_unknown_jobs_stay_background(self):
        web = (BACKEND_ROOT / "scripts/install_pilot_web_launch_agent.sh").read_text()
        active_lines = "\n".join(
            line for line in web.splitlines() if not line.lstrip().startswith("#")
        )
        self.assertIn("Add :ProcessType string Interactive", active_lines)
        self.assertNotIn("Add :ProcessType string Background", active_lines)
        runtime = (BACKEND_ROOT / "scripts/install_pilot_import_runtime.sh").read_text()
        # 原只检查Web；核心Redis与Worker也必须使用同一优先级。
        self.assertIn(
            'if [[ "$label" == "$LABEL_WEB" || "$label" == "$LABEL_REDIS" || "$label" == "$LABEL_WORKER" ]]',
            runtime,
        )
        self.assertIn("Add :ProcessType string Interactive", runtime)
        self.assertIn("Add :ProcessType string Background", runtime)

    def test_pilot_launch_paths_enable_the_read_only_fixed_graph_engine(self) -> None:
        for relative_path in (
            "scripts/install_pilot_web_launch_agent.sh",
            "scripts/start_pilot_web.sh",
        ):
            content = (BACKEND_ROOT / relative_path).read_text(encoding="utf-8")
            self.assertIn("QA_CORE_MULTI_AGENT_ENABLED", content)
            self.assertIn("true", content)
            self.assertIn("QA_CORE_MULTI_AGENT_RECORDING_ENABLED", content)

    def test_startup_probes_are_quiet_and_allow_a_cold_start_window(self) -> None:
        for relative_path in (
            "scripts/install_pilot_web_launch_agent.sh",
            "scripts/start_pilot_web.sh",
        ):
            content = (BACKEND_ROOT / relative_path).read_text(encoding="utf-8")
            self.assertIn("for _ in {1..45}; do", content)
            self.assertIn("curl --fail --silent --connect-timeout 2 --max-time 2", content)
            self.assertIn(" >/dev/null 2>&1; then", content)
            self.assertNotIn("--show-error --connect-timeout", content)

    def test_web_installer_does_not_disable_an_existing_import_runtime(self) -> None:
        content = (BACKEND_ROOT / "scripts/install_pilot_web_launch_agent.sh").read_text(
            encoding="utf-8"
        )
        self.assertNotIn('"QA_CORE_ENABLE_WORKER false"', content)

    def test_web_installer_can_upgrade_its_own_running_launch_agent(self) -> None:
        content = (BACKEND_ROOT / "scripts/install_pilot_web_launch_agent.sh").read_text(
            encoding="utf-8"
        )
        bootout = content.index('launchctl bootout "$USER_DOMAIN/$LABEL"')
        port_guard = content.index("if lsof -nP -iTCP:8011")
        self.assertLess(bootout, port_guard)
        self.assertIn("wait_for_agent_unloaded", content)
        self.assertIn("for _ in {1..20}; do", content)

    def test_import_runtime_is_safe_with_external_pi_and_uses_one_worker_process(self) -> None:
        content = (BACKEND_ROOT / "scripts/install_pilot_import_runtime.sh").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("PILOT_EXTERNAL_AI_MUST_BE_DISABLED", content)
        self.assertIn('"QA_CORE_EXTERNAL_AI_ENABLED false"', content)
        self.assertIn("--concurrency=1", content)
        self.assertIn('wait_for_agent_unloaded "$label"', content)
        self.assertIn('wait_for_agent_unloaded "$LABEL_WEB"', content)

    def test_example_keeps_the_multi_agent_engine_opt_in(self) -> None:
        content = (REPOSITORY_ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("QA_CORE_MULTI_AGENT_ENABLED=false", content)

    def test_release_gate_forces_an_isolated_public_synthetic_test_environment(self) -> None:
        content = (BACKEND_ROOT / "scripts/run_stability_release_checks.sh").read_text(
            encoding="utf-8"
        )
        for setting in (
            "export QA_CORE_ENV=test",
            "export QA_CORE_TESTING=true",
            "export QA_CORE_EXTERNAL_AI_ENABLED=false",
            "export QA_CORE_AGENT_RUNTIME=qa_core",
            "export QA_CORE_MULTI_AGENT_ENABLED=false",
            "export QA_CORE_PILOT_MOCK_TOOLS_ENABLED=false",
            "export QA_CORE_PI_EXTERNAL_MODEL_ENABLED=false",
        ):
            self.assertIn(setting, content)
        self.assertIn("zsh -n scripts/*.sh", content)

    def test_public_demo_isolated_from_pilot_only_environment_settings(self) -> None:
        content = (BACKEND_ROOT / "scripts/start_local_demo.sh").read_text(encoding="utf-8")
        for setting in (
            "RAG_PROVIDER=local",
            "MODEL_PROVIDER=disabled",
            "QA_CORE_ENV=dev",
            "QA_CORE_TESTING=false",
            "QA_CORE_MOCK_SYSTEM_ENABLED=true",
            "QA_CORE_DATABASE_URL=",
            "QA_CORE_KNOWLEDGE_RAG_ENABLED=false",
            "QA_CORE_METRIC_SOURCE_SYSTEM=",
            "QA_CORE_EXECUTION_RECORDING_ENABLED=false",
            "QA_CORE_REDIS_URL=",
            "QA_CORE_ENABLE_WORKER=false",
            "QA_CORE_PILOT_MOCK_TOOLS_ENABLED=false",
            "QA_CORE_PI_EXTERNAL_MODEL_ENABLED=false",
            "QA_CORE_AGENT_RUNTIME=qa_core",
            "QA_CORE_MULTI_AGENT_ENABLED=false",
            "QA_CORE_MULTI_AGENT_RECORDING_ENABLED=false",
            "QA_CORE_CONVERSATION_CONTEXT_PERSISTENCE_ENABLED=false",
            "QA_CORE_CATALOG_SOURCE=bundled",
        ):
            self.assertIn(setting, content)


if __name__ == "__main__":
    unittest.main()
