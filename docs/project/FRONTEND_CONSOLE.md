# 运营控制台前端合同（Vue 3 + Vite）

> 状态：`1.0-verified`（公开合成回归 585 项通过；控制台契约测试 8 项通过）
> 确认日期：2026-09-19
> 适用范围：本机 `dev` / `test` / `pilot` 的控制台页面

## 1. 为什么换成 Vue 3 + Vite

上一版是零框架原生三文件实现（`index.html` + `styles.css` + `app.js`，1555 行、94 个顶层函数）。
功能面持续增长后出现三个实际问题：DOM 字符串拼接难以维护、视图切换时状态容易丢失、
样式与结构散落在同一篇长文件里。本次改为组件化实现，同时保留两条不可让步的约束：

1. **运行时零 Node 依赖**：构建产物提交进仓库，Pilot 与低配 Mac 直接跑，不需要 npm。
2. **接口与安全契约不变**：认证、CSRF、流式协议、白名单轨迹、拒答口径全部照旧。

## 2. 目录与产物

| 路径 | 职责 |
| --- | --- |
| `frontend/` | 源码（Vue SFC、组合式状态、设计令牌） |
| `frontend/src/styles/tokens.css` | **唯一**设计令牌来源：颜色、字体、间距、动效、布局刻度 |
| `frontend/src/api/client.js` | 受控 API 客户端：CSRF、错误映射、SSE 解析、401 统一处理 |
| `app/static/` | **构建产物**（`index.html` + `assets/*.js|css`），由 FastAPI 直接提供 |
| `tests/test_web_ui.py` | 构建产物契约回归（外壳、端点覆盖、自包含性、产物位置） |

`vite.config.js` 固定 `base: "/static/"` 与 `outDir: "../app/static"`，`emptyOutDir` 打开，
因此每次构建都会清掉上一版哈希资源，不会出现两套前端并存。

## 3. 重建流程

```bash
cd frontend
npm install --registry=https://registry.npmmirror.com   # 仅在需要重建时执行
npm run build                                            # 产物写入 app/static/
```

开发调试：`npm run dev`（默认 5273 端口，`/api` 代理到本机 8011）。

构建产物必须与源码一同提交：只改 `app/static/` 而不改 `frontend/`（或反之）视为不一致交付。

## 4. 设计系统

- **色板**：暖米白纸感底（`--canvas #F6F1E7`）＋ 陶土橙主色（`--clay #C4653B`）
  ＋ 橄榄绿正向（`--olive #6E7F52`）＋ 琥珀警示 ＋ 砖红错误；全部去饱和，
  不出现渐变光晕、玻璃拟态或霓虹强调色。
- **字体**：标题与大数字用衬线（`--font-serif`），界面正文用系统无衬线，
  标识与路径用等宽；数字统一 `tabular-nums` 对齐。
- **形状**：1px 暖色细线 + 极浅暖阴影 + 克制圆角；层级靠留白与字重，不靠装饰。
- **动效**：120–260ms、`cubic-bezier(.2,.7,.3,1)`，仅用于状态变化，
  并遵循 `prefers-reduced-motion`。

任何组件只允许引用 `tokens.css` 中的变量，不得写死颜色、字号或间距。

## 5. 交互与人体工程学约定

- **布局**：左侧导航（可折叠为图标栏）＋ 主工作区；问答页与智能体中心为双栏
  （列表/目录 + 详情），长表单固定在两栏栅格内，避免滚动迷失。
- **面板可调**（`state/layout.js` + `ui/AppSplit.vue` + `ui/AppCollapsible.vue`）：
  - 分栏分隔条可拖动调整宽度或高度；双击恢复默认；分隔条可聚焦，
    方向键微调、`Home`/`End` 直达最小/最大；尺寸写入本机偏好，刷新后保持。
  - 折叠与尺寸互相独立：展开后回到折叠前的尺寸，不会“越折越小”。
  - 问答页：会话列表可折叠（折叠后标题栏保留“会话列表 · N 条最近提问”入口）、
    数据范围与状态面板可折叠（默认收起）、对话历史与输入区之间可上下拖动调整输入区高度。
  - 知识库：发布表单与版本记录两栏可左右拖动；每份资料（父级版本下的子项）可折叠、
    可用手柄拖动或用上移/下移按钮调整顺序，发布按当前顺序提交。
  - 智能体中心：目录与详情两栏可左右拖动。
  - 布局偏好只存本机浏览器（`qa-core-layout-v1:*`），不含任何业务内容；
    存储不可用时静默降级为当场生效。
- **键盘**：`Enter` 发送、`Shift+Enter` 换行、`Esc` 停止当前轮、
  `⌘K`/`Ctrl+K` 命令面板、`Alt+1..8` 直达八个视图。
- **状态可见**：顶栏常驻服务就绪与数据范围（模式/日期/批次）；
  所有异步操作就地显示进度与结果，错误保留服务端请求编号。
- **不猜不补**：无数据时展示“为什么没有、下一步做什么”，不伪造指标、不留空壳面板。
- **表单**：标签常驻（不以占位符替代）、必填显式标注、错误贴近字段、
  提交按钮在预检通过前置灰；文件支持点击与拖放并回显名称与体积。

## 6. 接口契约

控制台只访问同源 `/api/v1/*`，端点清单与 `frontend/src/api/client.js` 一一对应，
并由 `tests/test_web_ui.py::test_bundle_covers_every_console_api_endpoint` 断言全覆盖。

- **写操作**：携带 `X-CSRF-Token`（取自 `qa_core_csrf` Cookie）。
- **流式问答**：`POST /api/v1/chat/stream`，事件 `accepted` / `complete` / `cancelled` / `error`；
  停止走 `POST /api/v1/chat/streams/{client_turn_id}/cancel`，取消是幂等的。
- **会话**：`qa-core-chat-session-v7` 保存会话标识、`qa-core-chat-turns-v7` 保存最近 20 轮；
  “新建会话”同时调用 `DELETE /api/v1/chat/sessions/{id}/memory` 清除短期上下文。
- **数据导入工作区**：采用“手动文件 / 外部系统”两条清晰入口。手动文件按“资料类型 → 批次和文件 →
  预检/提交”执行；外部系统按“选择连接器 → 填写接入计划 → 保存草稿”执行，连接器筛选、配置表单与
  草稿列表同处一页。此结构对应成熟数据集成产品常用的选择来源、配置同步、再提交连接的分段流程。
- **数据导入目录与草稿**：`GET /api/v1/imports/capabilities`仅返回手动上传模板、常用系统和每个系统
  支持的授权/同步/频率选项；`POST`及`GET /api/v1/imports/connector-drafts`只保存和读取当前负责人的
  非敏感连接计划摘要。它们不返回凭据、OAuth 地址、资源值或真实连接状态，也不发起第三方调用。
  当前可用手动模板是销量明细（商品主表 + 订单明细）和库存快照（单日完整 CSV）。
- **自包含**：产物中不得出现任何 CDN 或第三方接口地址（测试会拦截），
  唯一允许的外部字符串是 XML 命名空间与 Vue 运行时告警文档链接。

## 7. 验收

```bash
QA_CORE_ENV=test QA_CORE_TESTING=true QA_CORE_EXTERNAL_AI_ENABLED=false \
  QA_CORE_AGENT_RUNTIME=qa_core .venv/bin/python -m unittest tests.test_web_ui -v
```

浏览器验收（负责人执行）：打开 `http://127.0.0.1:8011`，依次确认
① 顶栏显示数据范围与服务状态；② 页面在窄屏（≤1080px）折为单栏且无横向滚动；
③ 问答流式输出可停止与重试；④ 智能体中心按业务域分组并显示技能规范与版本操作。
