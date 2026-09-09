import asyncio
import os
import unittest

import httpx

os.environ["RAG_PROVIDER"] = "local"
os.environ["QA_CORE_CATALOG_SOURCE"] = "bundled"

from app.main import app


class WebUiTests(unittest.TestCase):
    def get_asgi(self, path: str) -> httpx.Response:
        async def send_request() -> httpx.Response:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                return await client.get(path)

        return asyncio.run(send_request())

    def test_home_serves_minimal_web_surface(self) -> None:
        response = self.get_asgi("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-cache")
        self.assertIn("/static/styles.css?v=20260910-ui5", response.text)
        self.assertIn("/static/app.js?v=20260910-ui5", response.text)
        for label in (
            "运营问答",
            "数据导入",
            "任务状态",
            "系统看板",
            "服务总览",
            "导入质量与等待状态",
            "RAG、降级、模型与缓存",
            "刷新 Dashboard",
            "管理员登录",
            "新建会话",
            "受控运营会话",
            "只基于当前授权的数据与知识回答",
            "当前会话边界",
            "chat-workspace",
            "商品主表",
            "订单明细",
            "授权登记编号",
            "Agent Studio",
            "本地多 Agent 控制台",
            "注册 Agent 与权限",
            "执行图与发布",
            "执行轨迹",
            "评测基线",
            "平台设置",
        ):
            self.assertIn(label, response.text)

    def test_web_assets_are_available(self) -> None:
        self.assertEqual(self.get_asgi("/static/styles.css").status_code, 200)
        script = self.get_asgi("/static/app.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn("/api/v1/chat", script.text)
        self.assertIn("/api/v1/system/status", script.text)
        self.assertIn("/api/v1/auth/logout", script.text)
        self.assertIn("/api/v1/imports/tasks", script.text)
        self.assertIn("/api/v1/imports", script.text)
        self.assertIn("/api/v1/chat/sessions/", script.text)
        self.assertIn("/api/v1/system/metrics/api", script.text)
        self.assertIn("/api/v1/system/metrics/imports", script.text)
        self.assertIn("/api/v1/system/metrics/ai", script.text)
        self.assertIn("完成进度", script.text)
        self.assertIn("submitImport", script.text)
        self.assertIn("handleAuthenticationRequired", script.text)
        self.assertIn("renderChatHistory", script.text)
        self.assertIn("qa-core-chat-turns-v1", script.text)

    def test_knowledge_page_supports_multi_document_text_file_loading(self) -> None:
        page = self.get_asgi("/")
        script = self.get_asgi("/static/app.js")

        self.assertIn('data-knowledge-file type="file" accept=".txt,text/plain"', page.text)
        self.assertIn('id="add-knowledge-document"', page.text)
        self.assertIn("MAX_KNOWLEDGE_FILE_BYTES", script.text)
        self.assertIn("loadKnowledgeFile", script.text)

    def test_studio_page_renders_platform_agents_workflows_runs_and_publish(self) -> None:
        page = self.get_asgi("/")
        script = self.get_asgi("/static/app.js")

        self.assertIn('data-view="studio"', page.text)
        self.assertIn('id="studio-view"', page.text)
        self.assertIn("/api/v1/agents/platform", script.text)
        self.assertIn("/api/v1/agent-runs", script.text)
        self.assertIn("publishWorkflow", script.text)
        self.assertIn("renderStudioRuns", script.text)
        self.assertIn("loadStudio", script.text)

    def test_studio_ui_exposes_domain_grouping_and_labels(self) -> None:
        page = self.get_asgi("/")
        script = self.get_asgi("/static/app.js")

        self.assertIn('id="studio-domain-list"', page.text)
        self.assertIn("renderStudioDomains", script.text)
        self.assertIn("studioGroupedByDomain", script.text)
        self.assertIn("DOMAIN_LABELS", script.text)
        self.assertIn("customer_service: \"智能客服\"", script.text)
        self.assertIn("domainLabel", script.text)


if __name__ == "__main__":
    unittest.main()
