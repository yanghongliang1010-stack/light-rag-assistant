"""运营控制台前端契约：SPA 外壳、构建产物、API 覆盖与自包含性。

前端源码在 frontend/（Vue 3 + Vite），构建产物提交到 app/static/，
由 FastAPI 直接提供；运行时不需要 Node，因此测试只断言“构建产物存在且
契约完整”，不在此处执行打包。文本标签经编译后位于 JS 产物中。
"""

from __future__ import annotations

import asyncio
import os
import re
import unittest
from pathlib import Path

import httpx

os.environ.setdefault("QA_CORE_AGENT_RUNTIME", "qa_core")
os.environ["RAG_PROVIDER"] = "local"
os.environ["QA_CORE_CATALOG_SOURCE"] = "bundled"

from app.main import app  # noqa: E402

STATIC_DIR = Path(__file__).resolve().parents[1] / "app" / "static"
FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"

# 控制台必须覆盖的 API 端点（与 frontend/src/api/client.js 一一对应）。
REQUIRED_API_PATHS = (
    "/api/v1/auth/login",
    "/api/v1/auth/logout",
    "/api/v1/auth/me",
    "/api/v1/chat/stream",
    "/api/v1/chat/streams/",
    "/api/v1/chat/sessions/",
    "/api/v1/products",
    "/api/v1/knowledge-bases",
    "/api/v1/imports",
    "/api/v1/imports/preview",
    "/api/v1/imports/tasks",
    "/api/v1/health/ready",
    "/api/v1/system/status",
    "/api/v1/system/metrics/api",
    "/api/v1/system/metrics/imports",
    "/api/v1/system/metrics/ai",
    "/api/v1/agents",
    "/api/v1/agents/platform",
    "/api/v1/agents/eval-baseline",
    "/api/v1/agent-runs",
    "/api/v1/workflows",
    "/api/v1/releases",
    "/api/v1/feedback",
)

REQUIRED_VIEW_LABELS = (
    "智能问答",
    "商品与库存",
    "知识库",
    "数据导入",
    "任务中心",
    "智能体中心",
    "运行监控",
    "反馈与设置",
)

ASSET_PATTERN = re.compile(r"/static/assets/[A-Za-z0-9._-]+")


class WebUiTests(unittest.TestCase):
    def get_asgi(self, path: str) -> httpx.Response:
        async def send_request() -> httpx.Response:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                return await client.get(path)

        return asyncio.run(send_request())

    def _bundle(self) -> tuple[str, str]:
        home = self.get_asgi("/")
        assets = ASSET_PATTERN.findall(home.text)
        script = next((item for item in assets if item.endswith(".js")), "")
        stylesheet = next((item for item in assets if item.endswith(".css")), "")
        self.assertTrue(script, "首页必须引用构建后的 JS 产物")
        self.assertTrue(stylesheet, "首页必须引用构建后的 CSS 产物")
        return self.get_asgi(script).text, self.get_asgi(stylesheet).text

    def test_home_serves_built_spa_shell(self) -> None:
        response = self.get_asgi("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-cache")
        self.assertIn('lang="zh-CN"', response.text)
        self.assertIn('<div id="app">', response.text)
        self.assertIn("QA Core", response.text)
        assets = ASSET_PATTERN.findall(response.text)
        self.assertTrue(any(item.endswith(".js") for item in assets))
        self.assertTrue(any(item.endswith(".css") for item in assets))
        # 不允许内联脚本：入口只能是构建产物模块。
        self.assertNotIn("<script>", response.text)

    def test_build_assets_are_served_with_content(self) -> None:
        home = self.get_asgi("/")
        for asset in ASSET_PATTERN.findall(home.text):
            with self.subTest(asset=asset):
                response = self.get_asgi(asset)
                self.assertEqual(response.status_code, 200)
                self.assertGreater(len(response.content), 0)

    def test_bundle_covers_every_console_api_endpoint(self) -> None:
        script, _ = self._bundle()
        for path in REQUIRED_API_PATHS:
            with self.subTest(path=path):
                self.assertIn(path, script)

    def test_bundle_covers_all_eight_views(self) -> None:
        script, _ = self._bundle()
        for label in REQUIRED_VIEW_LABELS:
            with self.subTest(label=label):
                self.assertIn(label, script)

    def test_bundle_keeps_streaming_and_evidence_contracts(self) -> None:
        script, _ = self._bundle()
        # 只断言字符串常量与属性键：压缩后局部函数名会被改写。
        for contract in (
            "qa_core_csrf",
            "X-CSRF-Token",
            "CHAT_STREAM_UNSUPPORTED",
            "client_turn_id",
            "answer_mode",
            "session_context",
            "agent_run_id",
            "controlled_fact",
            "controlled_trend",
            "qa-core-chat-session-v7",
            "qa-core-chat-turns-v7",
            "mock-local-experience",
            "检索状态",
            "缓存状态",
            "本轮实际调用",
            "查看本次依据",
        ):
            with self.subTest(contract=contract):
                self.assertIn(contract, script)

    def test_bundle_exposes_resizable_panels_and_collapse_controls(self) -> None:
        """面板可折叠 / 分栏可拖动 / 知识库资料可调序的界面契约。"""
        script, _ = self._bundle()
        for contract in (
            # 布局偏好持久化与分栏原语
            "qa-core-layout-v1",
            "split__divider",
            "separator",
            "拖动调整大小",
            # 问答页：会话列表折叠、数据范围折叠、输入区高度可拖
            "收起会话列表",
            "数据范围与状态",
            "chat:sessions",
            "chat:composer",
            # 知识库：分栏可拖 + 资料上下调序与折叠
            "knowledge:split",
            "上移一位（父级版本内的顺序）",
            "下移一位（父级版本内的顺序）",
            "按住拖动可调整顺序",
            # 智能体中心：目录分栏可拖
            "studio:agents",
        ):
            with self.subTest(contract=contract):
                self.assertIn(contract, script)

    def test_console_is_self_contained_without_external_origins(self) -> None:
        home = self.get_asgi("/")
        script, stylesheet = self._bundle()
        # 允许项仅限：本机地址、XML 命名空间（w3.org）与 Vue 运行时的
        # 告警文档链接（纯字符串，不产生网络请求）。任何 CDN 或第三方
        # 接口地址都必须被这条断言拦住。
        allowed = (
            "http://127.0.0.1",
            "https://127.0.0.1",
            "www.w3.org",
            "vuejs.org/error-reference",
        )
        for name, body in (("home", home.text), ("bundle", script), ("stylesheet", stylesheet)):
            with self.subTest(part=name):
                for match in re.findall(r"https?://[^\s\"')]+", body):
                    self.assertTrue(
                        any(match.startswith(prefix) or prefix in match for prefix in allowed),
                        f"{name} 不应引用外部来源：{match}",
                    )

    def test_build_output_lives_in_static_dir_without_legacy_assets(self) -> None:
        self.assertTrue((STATIC_DIR / "index.html").is_file())
        assets_dir = STATIC_DIR / "assets"
        self.assertTrue(assets_dir.is_dir(), "构建产物必须落在 app/static/assets/")
        self.assertTrue(any(assets_dir.glob("app.*.js")))
        self.assertTrue(any(assets_dir.glob("*.css")))
        # 旧的零框架产物必须已经移除，避免两套前端并存。
        self.assertFalse((STATIC_DIR / "app.js").exists())
        self.assertFalse((STATIC_DIR / "styles.css").exists())

    def test_frontend_sources_are_present_for_rebuild(self) -> None:
        self.assertTrue((FRONTEND_DIR / "package.json").is_file())
        self.assertTrue((FRONTEND_DIR / "vite.config.js").is_file())
        self.assertTrue((FRONTEND_DIR / "src" / "App.vue").is_file())
        self.assertTrue((FRONTEND_DIR / "src" / "main.js").is_file())
        config = (FRONTEND_DIR / "vite.config.js").read_text(encoding="utf-8")
        self.assertIn('outDir: "../app/static"', config)
        self.assertIn('base: "/static/"', config)


if __name__ == "__main__":
    unittest.main()
