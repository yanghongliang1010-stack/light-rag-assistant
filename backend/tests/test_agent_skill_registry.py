# =============================================================================
# QA Core 模块说明：backend/tests/test_agent_skill_registry.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import unittest
from dataclasses import replace

from app.agent_skill_registry import (
    AGENT_SKILL_ASSIGNMENTS,
    SKILLS_ROOT,
    runtime_rules_enforceable,
    skill_details_for,
    skill_runtime_rules_for,
)
from app.multi_agent_control_plane import build_default_control_plane


class AgentSkillRegistryTests(unittest.TestCase):
    def test_every_default_agent_has_exactly_two_existing_skill_documents(self) -> None:
        agents = build_default_control_plane().list_agents()

        self.assertEqual(set(AGENT_SKILL_ASSIGNMENTS), {agent.agent_key for agent in agents})
        self.assertEqual(sum(len(skills) for skills in AGENT_SKILL_ASSIGNMENTS.values()), 26)
        for agent in agents:
            self.assertEqual(agent.skill_names, AGENT_SKILL_ASSIGNMENTS[agent.agent_key])
            self.assertEqual(len(agent.skill_names), 2)
            for skill_name in agent.skill_names:
                content = (SKILLS_ROOT / agent.agent_key / skill_name / "SKILL.rule").read_text(
                    encoding="utf-8"
                )
                self.assertIn(f"name: {agent.agent_key}-{skill_name}", content)
                self.assertIn("description:", content)

            details = skill_details_for(agent.agent_key)
            self.assertEqual(tuple(detail.name for detail in details), agent.skill_names)
            self.assertTrue(all(detail.title and detail.description for detail in details))
            self.assertTrue(all(len(detail.revision) == 12 for detail in details))
            self.assertTrue(
                all(
                    detail.source_path.startswith(f"agent_skills/{agent.agent_key}/")
                    and detail.source_path.endswith("/SKILL.rule")
                    for detail in details
                )
            )

    def test_compiled_rules_are_runtime_enforceable_and_tampering_is_rejected(self) -> None:
        rules = skill_runtime_rules_for("evidence-guard", AGENT_SKILL_ASSIGNMENTS["evidence-guard"])

        self.assertTrue(runtime_rules_enforceable("evidence-guard", rules))
        self.assertFalse(
            runtime_rules_enforceable(
                "evidence-guard",
                (replace(rules[0], rule="[evidence-completeness] arbitrary text"), rules[1]),
            )
        )


if __name__ == "__main__":
    unittest.main()
