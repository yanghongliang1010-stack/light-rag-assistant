# 优点智能 · QA Core

QA Core 是一个 Vue 3 + FastAPI 的运营问答与 AI 工作台，集成商品、授权资料、数据导入、任务、智能体、可视化创作流程、素材及投放分析。

## 技术栈

- 前端：Vue 3、Vite、Vue Flow、ECharts、Dexie、原生 CSS。
- 后端：Python 3.12、FastAPI、Uvicorn、SQLAlchemy、Alembic、Argon2。
- 数据与后台任务：PostgreSQL、Redis、Celery；创作任务使用独立的进程内线程执行器。
- 智能体：原生 QA、固定 DAG、受控 Supervisor，以及可选的 Node Pi 运行时。
- 媒体与办公输出：Pillow、FFmpeg、ReportLab、XlsxWriter。

## 环境要求

Python 3.12、Node.js 22.19 或更新的兼容版本、npm。现有本机启动脚本使用 zsh。正式持久化和异步导入还需要 PostgreSQL、Redis 以及 Worker／Beat。

## 安装与构建

在项目根目录执行：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
```

前端构建输出到 `backend/app/static/`，由后端同源提供。GitHub 不保存编译出的哈希 JS／CSS，因此首次启动前必须构建。字体、图片及示例媒体属于运行所需资源，随源码保留。

## 本机合成演示

```bash
zsh backend/scripts/start_local_demo.sh
```

打开 `http://127.0.0.1:8010/`。停止：

```bash
zsh backend/scripts/stop_local_demo.sh
```

此启动方式使用公开合成数据，不读取私有数据库、不调用外部模型。登录方式依当前演示认证配置；不要使用或公开真实工作区凭据。

## 前端开发

先启动后端，再执行：

```bash
npm --prefix frontend run dev
```

默认开发地址 `http://127.0.0.1:5273/`；Vite 的 API 默认代理到 `http://127.0.0.1:8011/`。需要代理到合成演示时：

```bash
QA_CORE_API_PROXY=http://127.0.0.1:8010 npm --prefix frontend run dev
```

## 持久化工作区配置

参考 `.env.example` 在本地配置环境变量，不要提交实际 `.env`。示例文件不是自动启用所有功能的开关；Web、Worker 和迁移进程需通过既有受控启动方式加载同一套配置。

- `QA_CORE_DATABASE_URL`：PostgreSQL 连接；凭据只保存在私有环境。
- Redis、Worker、模型及导入配置：按 `.env.example` 中对应注释设置。
- 数据库升级使用 Alembic；实际数据库迁移、恢复前应验证可恢复备份。
- 账号密码注册通过 `QA_CORE_PUBLIC_REGISTRATION_ENABLED` 控制，默认关闭；新用户角色固定为普通用户。旧邮箱验证能力另受其配置控制。
- 密码以 Argon2 哈希保存；权限由服务端校验。问答历史按认证用户 ID 归属，不能以浏览器缓存替代身份验证。
- 商品等业务数据属于共享工作区，不是已经实现多租户隔离的 SaaS。

## 常用操作

| 功能 | 使用方式 |
| --- | --- |
| 商品 | 手动新增／编辑，上传商品、销量或库存文件；查看在当前商品行下展开。 |
| 外部数据接入 | 管理外部连接及同步任务；共享商品发布链路，不另建重复商品库。 |
| 资料 | 上传授权正文，配置切分并发布知识版本，供检索问答使用。 |
| 问答 | 对结构化事实和授权资料提问；数字由确定性查询计算，资料回答带来源。 |
| 流程编排 | 创建并命名用户工作流，配置节点及连线，支持全屏和人工确认步骤。 |
| 创作／素材 | 选择商品、参考素材和模板，生成或合成内容，审阅后归档。 |
| 智能投放 | 查看报表、诊断和预算预览；不等于已授权执行真实广告花费。 |
| 外观 | 设置主题、背景、模块与 LED 跑马灯效果。 |
| 平台展示模式 | 通过界面开关或 `?showcase=1` 使用隔离合成数据；真实认证仍受原权限控制。 |

真实接口出错时显示错误，不自动替换成模拟成功。真实图片／视频厂商、广告平台和云端模型需要另行配置凭据、授权、费用约束及验收。

## 智能体运行规则

`QA_CORE_AGENT_RUNTIME` 支持 `qa_core`、`multi_agent`、`supervisor` 和 `pi`；源码默认 `qa_core`。工具调用受角色、白名单、超时与证据边界约束。Supervisor 是受控规则调度，不是无限自由规划。

运行时提示和工具规则位于 `backend/agent_skills/**/SKILL.rule`，属于执行定义而非使用文档。Pi 需要额外安装：

```bash
npm --prefix backend/pi-runtime ci
```

当前文本模型适配使用兼容 Chat Completions 协议；本地检索采用 TF-IDF、BM25、RRF 与本地重排。不要将项目描述为默认使用 React、LangGraph 或大型向量数据库。

## 检查与测试命令

```bash
npm --prefix frontend test
npm --prefix frontend run build
.venv/bin/python backend/scripts/run_public_tests.py
npm --prefix frontend run test:e2e
```

浏览器测试所需浏览器及环境按 `frontend/playwright.config.*` 与 CI 配置准备。上述命令是使用说明，不表示本次 Git 提交已执行完整回归。合成测试不替代真实数据、正式账号、外部厂商或长期稳定性验收。

## 目录

```text
frontend/src/          页面、组件、状态、服务合同与模拟服务
frontend/tests/        前端单元测试
frontend/e2e/          浏览器场景
backend/app/          HTTP API、领域服务、检索、运行时与任务处理
backend/agent_skills/  Agent 执行规则
backend/migrations/    数据库迁移
backend/scripts/       启动、维护与检查脚本
backend/tests/         后端测试
backend/evaluation/    评测代码和公开合成案例
backend/pi-runtime/    可选 Node 运行时
```

## 仓库内容规则

GitHub 当前版本保留项目源码、依赖和运行配置、测试、必要公开样本、运行资源、许可证及本使用说明。其他维护文档、设计稿、截图、测试报告、生成目录、缓存与私有数据不提交。本地文档可继续保留，受 `.gitignore` 排除。

历史提交保持可追溯，不使用强制推送清除历史。如需清除历史中曾经公开的内容，需单独执行历史重写；删除当前文件不等于从历史永久删除。

## 安全边界

默认只在本机回环地址运行。不要提交密钥、实际连接串、Cookie、数据库、用户上传、真实经营明细或私有日志；不要把未经授权的数据发送到模型或其他第三方。媒体及字体的许可和来源信息随对应运行资源保留。
