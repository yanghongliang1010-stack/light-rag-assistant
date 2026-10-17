# =============================================================================
# QA Core 模块说明：backend/tests/test_web_ui.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""运营控制台前端契约：SPA 外壳、构建产物、API 覆盖与自包含性。

前端源码在 frontend/（Vue 3 + Vite），构建产物提交到 backend/app/static/，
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
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"

# 控制台必须覆盖的 API 端点（与 frontend/src/api/client.js 一一对应）。
REQUIRED_API_PATHS = (
    "/api/v1/auth/login",
    "/api/v1/auth/logout",
    "/api/v1/auth/me",
    "/api/v1/auth/profile",
    "/api/v1/auth/profile/preferences",
    "/api/v1/chat/stream",
    "/api/v1/chat/streams/",
    "/api/v1/chat/sessions/",
    "/api/v1/products",
    "/api/v1/catalog/",
    "/api/v1/external/",
    "/api/v1/knowledge-bases",
    "/api/v1/knowledge-bases/duplicates",
    "/api/v1/imports",
    "/api/v1/imports/capabilities",
    "/api/v1/imports/connector-drafts",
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
    # 原旧视图标题 "商品与库存"；当前商品维护整合为商品目录。
    "商品目录",
    "知识库",
    "数据导入",
    "任务中心",
    "智能体中心",
    "运行监控",
    "反馈",
    "个人中心",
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
        self.assertIn("优点智能AI辅助系统", response.text)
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

    def test_bundle_covers_all_nine_views(self) -> None:
        script, _ = self._bundle()
        for label in REQUIRED_VIEW_LABELS:
            with self.subTest(label=label):
                self.assertTrue(label in script, f"当前静态构建缺少功能标签：{label}")

    def test_personal_center_has_safe_information_and_preference_controls(self) -> None:
        """个人中心必须提供资料、偏好和退出路径，且不采集联系方式正文。"""
        source = (FRONTEND_DIR / "src" / "views" / "ProfileView.vue").read_text(encoding="utf-8")
        for contract in (
            "个人信息",
            "界面偏好",
            "账号安全",
            "保存偏好",
            "退出登录",
            "email_configured",
            "phone_configured",
            "wechat_bound",
            "updateAccountPreferences",
            "profile__layout",
        ):
            with self.subTest(contract=contract):
                self.assertIn(contract, source)
        self.assertNotIn('type="email"', source)
        self.assertNotIn('type="tel"', source)

    def test_global_appearance_supports_image_video_and_independent_opacity(self) -> None:
        app_source = (FRONTEND_DIR / "src" / "App.vue").read_text(encoding="utf-8")
        profile_source = (FRONTEND_DIR / "src" / "views" / "ProfileView.vue").read_text(
            encoding="utf-8"
        )
        panel_source = (FRONTEND_DIR / "src" / "components" / "GlobalAppearance.vue").read_text(
            encoding="utf-8"
        )
        state_source = (FRONTEND_DIR / "src" / "state" / "appearance.js").read_text(
            encoding="utf-8"
        )
        for contract in (
            "选择全局背景",
            'accept="image/*,video/*"',
            'type="range"',
            "界面底板不透明度",
            "背景图片不透明度",
            "文字始终清晰",
            "不会上传服务器",
        ):
            with self.subTest(contract=contract):
                self.assertIn(contract, panel_source + state_source)
        for contract in (
            "URL.createObjectURL",
            "URL.revokeObjectURL",
            "--app-background-opacity",
            "--app-surface-alpha",
        ):
            with self.subTest(contract=contract):
                self.assertIn(contract, state_source)
        self.assertIn("<GlobalBackground />", app_source)
        # 原断言：self.assertIn("<GlobalAppearance />", app_source)
        self.assertIn('<GlobalAppearance v-if="appState.signedInUserId"', app_source)
        self.assertIn("打开全局外观", profile_source)
        self.assertNotIn('class="profile__page-background"', profile_source)
        self.assertTrue(
            (FRONTEND_DIR / "public" / "backgrounds" / "warm-watercolor-v1.png").is_file()
        )

    def test_warm_background_is_served_without_webgl_runtime(self) -> None:
        """网页使用静态暖色图片，不再装载 WebGL 场景运行时。"""
        response = self.get_asgi("/static/backgrounds/warm-watercolor-v1.png")
        self.assertEqual(response.status_code, 200)
        self.assertIn("image/png", response.headers["content-type"])
        self.assertTrue(response.content.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(len(response.content), 1000)
        script, _ = self._bundle()
        self.assertIsNone(re.search(r"pavilion\.[A-Za-z0-9_-]+\.js", script))
        self.assertNotIn("WebGLRenderer", script)

    def test_signed_out_shell_clears_and_hides_sensitive_workspace(self) -> None:
        app_source = (FRONTEND_DIR / "src" / "App.vue").read_text(encoding="utf-8")
        state_source = (FRONTEND_DIR / "src" / "state" / "app.js").read_text(encoding="utf-8")
        session_source = (FRONTEND_DIR / "src" / "state" / "session.js").read_text(encoding="utf-8")
        # 原登录门禁为内联auth-gate；当前独立AuthPage仍只允许登录后展示工作区。
        # self.assertIn('class="auth-gate"', app_source)
        self.assertIn('class="auth-stage"', app_source)
        self.assertIn("<AuthPage v-else", app_source)
        self.assertIn('<div v-if="appState.signedInUserId" class="shell"', app_source)
        self.assertIn("appState.signedInUserId && visited.has", app_source)
        self.assertIn("clearConversationWorkspace", state_source)
        self.assertIn('window.dispatchEvent(new CustomEvent("qa-core:signed-out"))', state_source)
        self.assertIn("localStorage.removeItem(CHAT_WORKSPACE_KEY)", session_source)

    def test_chat_workspace_keeps_switchable_deletable_local_conversations(self) -> None:
        """新建会话不得覆盖旧窗口；历史正文只保存在当前浏览器。"""
        view_source = (FRONTEND_DIR / "src" / "views" / "ChatView.vue").read_text(encoding="utf-8")
        state_source = (FRONTEND_DIR / "src" / "state" / "session.js").read_text(encoding="utf-8")
        for contract in (
            "搜索会话",
            "历史会话",
            "openSession",
            "deleteSession",
            "删除会话",
            "重命名会话",
        ):
            with self.subTest(contract=contract):
                self.assertIn(contract, view_source)
        for contract in (
            "qa-core-chat-workspace-v1",
            "MAX_SAVED_SESSIONS = 24",
            "MAX_SAVED_TURNS = 20",
            "localStorage.setItem",
            "migrateLegacyWorkspace",
            "persistConversationWorkspace",
        ):
            with self.subTest(contract=contract):
                self.assertIn(contract, state_source)
        self.assertIn("window.confirm", view_source)
        self.assertNotIn("password", state_source.lower())
        self.assertNotIn("token", state_source.lower())

    def test_chat_workspace_uses_a_responsive_conversation_drawer(self) -> None:
        """窄屏会话列表必须成为可关闭抽屉，不能继续挤压主对话区。"""
        view_source = (FRONTEND_DIR / "src" / "views" / "ChatView.vue").read_text(encoding="utf-8")
        style_source = (FRONTEND_DIR / "src" / "styles" / "chat-modern.css").read_text(
            encoding="utf-8"
        )
        for contract in (
            "sessionDrawerOpen",
            "toggleSessionDrawer",
            "chat__history-toggle",
            "chat__drawer-backdrop",
            "is-history-open",
            'v-if="!turns.length"',
        ):
            with self.subTest(contract=contract):
                self.assertIn(contract, view_source)
        for contract in (
            ".chat__drawer-backdrop",
            ".chat__history-toggle",
            ".chat.is-history-open",
            ".chat.is-sessions-collapsed .chat__sessions",
            "@media (prefers-reduced-motion: reduce)",
        ):
            with self.subTest(contract=contract):
                self.assertIn(contract, style_source)

    def test_data_import_bundle_exposes_manual_profiles_and_reserved_connector_directory(
        self,
    ) -> None:
        """库存快照/销量明细是可选手动上传；第三方目录必须明确为待授权。"""
        script, _ = self._bundle()
        for label in (
            # 原入口：数据导入、保存连接草稿、使用该来源上传 CSV。
            "外部数据接入",
            "销量明细 CSV",
            "库存快照 CSV",
            "外部 API 连接",
            "保存连接",
            "开始同步",
            "手动上传",
        ):
            with self.subTest(label=label):
                self.assertIn(label, script)

    def test_data_import_uses_a_compact_progress_band_not_a_duplicate_side_rail(self) -> None:
        """导入页将步骤放在主工作区上方，避免表单被重复导航挤压。"""
        # 原手工流程断言位于ImportView；按新分工检查商品页的上传组件。
        source = (
            FRONTEND_DIR / "src" / "components" / "catalog" / "ManualBusinessUpload.vue"
        ).read_text(encoding="utf-8")
        self.assertIn('class="import__steps"', source)
        self.assertIn("manualStage", source)
        self.assertIn("submitHint", source)
        self.assertNotIn("import__step-rail", source)
        external = (FRONTEND_DIR / "src" / "views" / "ImportView.vue").read_text(encoding="utf-8")
        active = re.sub(r"<!--.*?-->", "", external, flags=re.S)
        self.assertNotIn("AppFileDrop", active)
        self.assertNotIn('type="file"', active)
        self.assertIn("api.externalConnections()", active)

    def test_import_capabilities_api_returns_catalog_without_credentials(self) -> None:
        response = self.get_asgi("/api/v1/imports/capabilities")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["catalog_version"], "import-capabilities-v1")
        self.assertIn(
            "inventory_snapshot", {item["key"] for item in body["manual_upload_profiles"]}
        )
        self.assertIn("feishu_bitable", {item["key"] for item in body["connectors"]})
        self.assertNotIn("token", response.text.lower())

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
            "qa-core-chat-workspace-v1",
            "mock-local-experience",
            "历史会话",
            "会话已删除",
            "检索：",
            "缓存：",
            "调用工具：",
            "查看本次依据",
        ):
            with self.subTest(contract=contract):
                self.assertIn(contract, script)

    def test_bundle_exposes_workspace_and_collapse_controls(self) -> None:
        """问答保留会话和来源操作；知识库保留完整的发布与资料维护操作。"""
        script, _ = self._bundle()
        for contract in (
            # 布局偏好持久化与分栏原语
            "qa-core-layout-v1",
            "split__divider",
            "separator",
            "拖动调整大小",
            # 问答页：会话列表折叠、数据范围折叠、独立草稿和结构化回答
            "收起会话列表",
            "查看数据范围",
            "搜索会话",
            "复制回答",
            "复制代码",
            "会话消息",
            # 知识库：不再受旧的外层可拖分栏挤压；资料仍可调序与折叠
            "knowledge__workspace--rebuild",
            "发布知识库版本",
            "发布与版本",
            "上移一位（父级版本内的顺序）",
            "下移一位（父级版本内的顺序）",
            "按住拖动可调整顺序",
            # 知识库：常用输入直接展示，父子块策略按需展开
            "资料内容",
            "切分设置",
            "文档切分大小",
            "文档衔接",
            "检索片段大小",
            "占检索片段",
            "chunking_config",
            "资料内容已存在",
            "duplicate_source_names",
            # 智能体中心：目录分栏可拖
            "studio:agents",
        ):
            with self.subTest(contract=contract):
                self.assertIn(contract, script)
        self.assertNotIn("子块大小滑杆", script)

    def test_knowledge_overlap_percentage_uses_retrieval_chunk_size(self) -> None:
        """衔接发生在检索子片段中，比例必须使用同一片段大小。"""
        source = (FRONTEND_DIR / "src" / "views" / "KnowledgeView.vue").read_text(encoding="utf-8")
        helper = (FRONTEND_DIR / "src" / "state" / "knowledge-chunking.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("knowledgeOverlapPercent(chunkingConfig.value)", source)
        self.assertIn("normalized.child_chunk_overlap / normalized.child_chunk_size", helper)
        self.assertIn('label="检索片段大小"', source)

    def test_console_is_self_contained_without_external_origins(self) -> None:
        home = self.get_asgi("/")
        script, stylesheet = self._bundle()
        # 允许项仅限：本机地址、XML 命名空间（w3.org）与 Vue 运行时的
        # 告警文档链接与 Markdown 解析器文档链接（纯字符串，不产生网络请求）。任何 CDN 或第三方
        # 接口地址都必须被这条断言拦住。
        allowed = (
            "http://127.0.0.1",
            "https://127.0.0.1",
            "www.w3.org",
            "vuejs.org/error-reference",
            "github.com/markdown-it/markdown-it",
        )
        for name, body in (("home", home.text), ("bundle", script), ("stylesheet", stylesheet)):
            with self.subTest(part=name):
                for match in re.findall(r"https?://[^\s\"')]+", body):
                    # Markdown 的 URL 规范化器拼接协议，不包含实际第三方来源。
                    if name == "bundle" and re.match(r"^http://\$\{[\w$.]+\}", match):
                        continue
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
        self.assertIn('outDir: "../backend/app/static"', config)
        self.assertIn('base: "/static/"', config)


if __name__ == "__main__":
    unittest.main()
