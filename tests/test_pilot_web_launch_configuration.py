import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PilotWebLaunchConfigurationTests(unittest.TestCase):
    def test_pilot_launch_paths_enable_the_read_only_fixed_graph_engine(self) -> None:
        for relative_path in (
            "scripts/install_pilot_web_launch_agent.sh",
            "scripts/start_pilot_web.sh",
        ):
            content = (ROOT / relative_path).read_text(encoding="utf-8")
            self.assertIn("QA_CORE_MULTI_AGENT_ENABLED", content)
            self.assertIn("true", content)
            self.assertIn("QA_CORE_MULTI_AGENT_RECORDING_ENABLED", content)

    def test_startup_probes_are_quiet_and_allow_a_cold_start_window(self) -> None:
        for relative_path in (
            "scripts/install_pilot_web_launch_agent.sh",
            "scripts/start_pilot_web.sh",
        ):
            content = (ROOT / relative_path).read_text(encoding="utf-8")
            self.assertIn("for _ in {1..45}; do", content)
            self.assertIn("curl --fail --silent --connect-timeout 2 --max-time 2", content)
            self.assertIn(" >/dev/null 2>&1; then", content)
            self.assertNotIn("--show-error --connect-timeout", content)

    def test_web_installer_does_not_disable_an_existing_import_runtime(self) -> None:
        content = (ROOT / "scripts/install_pilot_web_launch_agent.sh").read_text(encoding="utf-8")
        self.assertNotIn('"QA_CORE_ENABLE_WORKER false"', content)

    def test_web_installer_can_upgrade_its_own_running_launch_agent(self) -> None:
        content = (ROOT / "scripts/install_pilot_web_launch_agent.sh").read_text(encoding="utf-8")
        bootout = content.index('launchctl bootout "$USER_DOMAIN/$LABEL"')
        port_guard = content.index("if lsof -nP -iTCP:8011")
        self.assertLess(bootout, port_guard)
        self.assertIn("wait_for_agent_unloaded", content)
        self.assertIn("for _ in {1..20}; do", content)

    def test_import_runtime_is_safe_with_external_pi_and_uses_one_worker_process(self) -> None:
        content = (ROOT / "scripts/install_pilot_import_runtime.sh").read_text(encoding="utf-8")
        self.assertNotIn("PILOT_EXTERNAL_AI_MUST_BE_DISABLED", content)
        self.assertIn('"QA_CORE_EXTERNAL_AI_ENABLED false"', content)
        self.assertIn("--concurrency=1", content)
        self.assertIn('wait_for_agent_unloaded "$label"', content)
        self.assertIn('wait_for_agent_unloaded "$LABEL_WEB"', content)

    def test_example_keeps_the_multi_agent_engine_opt_in(self) -> None:
        content = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("QA_CORE_MULTI_AGENT_ENABLED=false", content)

    def test_release_gate_forces_an_isolated_public_synthetic_test_environment(self) -> None:
        content = (ROOT / "scripts/run_stability_release_checks.sh").read_text(encoding="utf-8")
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


if __name__ == "__main__":
    unittest.main()
