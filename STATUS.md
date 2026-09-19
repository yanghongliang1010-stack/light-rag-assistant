# QA Core 落地版当前状态

## 当前阶段

控制台面板可折叠与可调尺寸（2026-09-19）：新增两个布局原语——`ui/AppSplit.vue`（可拖动
分栏：指针拖动、双击复位、方向键微调、Home/End 到限位、窄屏自动单列）与
`ui/AppCollapsible.vue`（可折叠区块，折叠后保留标题与摘要入口）；布局偏好经
`state/layout.js` 写入本机 `qa-core-layout-v1:*`，不含业务内容，展开后回到折叠前尺寸。
问答页：会话列表可折叠并保留“会话列表 · N 条最近提问”入口，数据范围与状态面板可折叠
（默认收起，状态记忆），对话历史与输入区之间可上下拖动调整输入区高度。
知识库：发布表单与版本记录两栏可左右拖动；每份资料作为父级版本下的子项可折叠，
并可用手柄拖动或上移/下移按钮调整顺序，发布按当前顺序提交。
智能体中心：目录与详情两栏可左右拖动。前端契约测试扩至 9 项（新增分栏/折叠契约断言），
全量回归保持通过；构建产物已更新并提交。

运营控制台前端重做（2026-09-19）：控制台从零框架原生三文件（1555 行单文件脚本）改为
Vue 3 + Vite 组件化实现，并整体重做视觉与交互。新方向为暖米白纸感 + 陶土橙色板，全部去饱和、
无渐变光晕与玻璃拟态；标题与数字使用衬线体，界面正文使用系统无衬线，数字统一等宽对齐。
布局改为左侧可折叠导航 + 双栏工作区（问答：会话列表/对话流/数据范围；智能体中心：目录/详情）。
人体工程学改动：⌘K 命令面板、Alt+1..8 直达视图、Esc 停止本轮、表单标签常驻与就近报错、
文件拖放回显、异步操作就地进度与结果、无数据时说明原因与下一步。
接口与安全契约未变：同源 `/api/v1/*`、CSRF 头、`accepted/complete/cancelled/error` 流式协议、
会话存储键 `v7`、白名单轨迹与拒答口径全部保留，端点覆盖率由前端契约测试断言。
部署形态保持零 Node 依赖：源码在 `frontend/`，构建产物提交进 `app/static/`，只有改 UI 时才需要构建
（栈与验收见 `docs/project/FRONTEND_CONSOLE.md`，依赖边界见 `DEPENDENCY_POLICY.md` §6）。
验证：`tests/test_web_ui.py` 重写为 8 项构建产物契约（SPA 外壳、资源可服务、23 个端点覆盖、
八视图标签、流式与证据契约、自包含性零外部来源、产物位置、源码可重建），全量回归 585 项通过（1 跳过）；
Pilot 8011 直接读到新产物（首页 200 `no-cache`，`assets/*.js|css` 均 200）。
浏览器目视验收待负责人执行（清单见 FRONTEND_CONSOLE.md §7）。

Pilot 工具 Mock 与连续经营分析收口（2026-09-11）：已在同一受认证 Pilot 配置中启用
`QA_CORE_PILOT_MOCK_TOOLS_ENABLED=true`。管理员登录、Supervisor 运行时和 PostgreSQL
审计保持不变；仅只读业务工具改用仓库内 `public-synthetic` 夹具，不读取或写入 Pilot
业务数据，也不调用外部模型。本轮完整门禁 `zsh scripts/run_stability_release_checks.sh`
通过：493 项测试、1 项可选集成跳过、Ruff、Node 语法、差异检查和 Mock HTTP 烟测均成功。
重启后的 8011 Pilot 已通过存活与就绪检查；以公开合成 P1001 执行“商品价格/库存 → 继续
经营分析”两轮本机运行验证：首轮实际步骤为 `get_product`，续问承接商品编号后实际步骤为
`get_product`、`get_product_performance`，两条白名单轨迹均已写入并从 PostgreSQL 回读核对。
Supervisor 委派轨迹现记录真实工具名，不再写成泛化的 `delegate`。以上达到代码、自动回归和
本机 Pilot/数据库运行验证；尚未由可接管浏览器完成这次更新后的登录与页面交互验收，也不构成
真实业务数据或真实外部模型验证。

8 项可用性收口（2026-09-11，自动验证通过，待负责人浏览器/Pilot 验收）：发布基线、
运行真值、执行轨迹、浏览器验收、模型可靠性、意图/上下文、Studio 维护和场景负载八项
已完成代码与公开合成自动验证收口。Agent Studio 不再把 `local_single_workspace` 当作
问答运行时；平台 API 与页面分别展示当前运行时及引用、固定图状态、定义来源和轨迹语义。
Mock 的多 Agent/Supervisor 现在启用进程内易失轨迹（仅白名单运行/步骤元数据，重启即清空），
Pilot 启动脚本会显式启用 PostgreSQL 轨迹记录，但实际持久化仍须在重启后的 Pilot 与已迁移
数据库中验证。Studio 增加工作流版本历史/字段差异、名称和说明的受控草稿校验与创建；
在线表单不能修改执行图、Agent 权限、工具或超时，发布仍由 `row_version` 乐观锁保护；
回退以从历史版本创建新草稿再发布的不可变方式完成。Pi 单回合硬等待默认 20 秒（3–30 秒
范围），连续两次 sidecar/事件失败会熔断 30 秒，运行时继续返回既有本地受控降级；新增严格
JSON 意图细化合同，未来模型细化只能在确定性候选之后处理低风险歧义，无法覆盖高风险和
缺失事实边界。Memory 扩展“商品查询→继续分析”承接，固定补回商品编号后触发双工具分析。
新增 `RELEASE_BASELINE_CONTRACT.md`、`WEB_STABILITY_ACCEPTANCE.md` 和
`benchmarks/run_mock_agent_scenario_load.py`。`zsh scripts/run_stability_release_checks.sh`：
487 项通过、1 项可选集成跳过，Ruff、Node 语法和差异检查通过，Mock HTTP 烟测返回
Supervisor、`get_expense_snapshot`、`mock_ephemeral` 与实际轨迹。场景负载：6 并发、48/48
商品查询→经营分析续问→报销委派场景完成，1.295 秒、37.06 场景/秒。以上仅为代码、自动
测试和本机临时 HTTP/Socket 证据；没有新发起 DeepSeek 调用，没有读 Pilot 业务数据，也未
验证真实 PostgreSQL 轨迹、真实模型可靠性或浏览器交互。受控 Browser 当前无可接管实例，
浏览器验收仍待负责人按清单执行。工作区已有大量前序未提交改动，为保护负责人改动，本轮
没有自动提交或打标签；需先确认纳入发布的文件清单。

稳定性发布收口（2026-09-11，自动门禁通过，待负责人浏览器验收）：针对问答连续追问
答非所问、工具调用不可见、Pi 暂时不可用即 503、Studio 单接口异常整页卡住和草稿发布
没有将页面版本带回校验等问题完成收口。Memory 新增受控的`session_context`：仅记录当前
意图、实体类型/编号和实际只读工具名，不保存聊天正文、业务数值或模型思维链；所有运行时
统一在回答后写入该状态。商品经营分析中的“下一步/怎么优化”会把已确认商品编号补回完整
问题，再重新进行`product_analysis`路由和双工具分析，不会把上一轮数字当作新问题答案。
新增公开合成意图/上下文合同：42 条直接意图、4 条连续上下文用例，覆盖商品查询/分析、
财务、CRM、趋势、授权知识库、澄清和受控拒答。Pi sidecar 或模型回合的可恢复异常现在返回
可辨识的`pi_local_fallback`本地受控结果与降级原因，不再把普通用户问题统一表现为 503。
聊天 UI 以可读中文显示系统意图、实际工具、会话承接和检索状态（`not_applicable`显示为
“本轮未使用知识库检索”）；Studio 用独立容错加载，某一接口失败只影响对应面板，并在草稿
发布时提交`row_version`做乐观并发校验。新增一键脚本
`scripts/run_stability_release_checks.sh`。隔离全量单测 481 项通过（1 项可选集成跳过），
Ruff 格式/静态检查、两份 Node 语法检查和差异检查通过；无外部模型的临时 HTTP Mock
端到端覆盖“报销单查询→Supervisor→Mock 工具”和“P1001 商品经营分析→下一步优化”两条链路，
均返回 200、实际工具和安全会话状态。该验证只使用公开合成数据和本地受控降级，不代表真实
模型自主选工具、真实 PostgreSQL 并发或浏览器交互均已验收。当前受控浏览器没有可接管实例；
且 8012 端口仍由旧服务进程占用，负责人验收前需重启为本次代码，避免继续看到旧 UI/旧响应。
补充短时负载回归：临时公开合成 HTTP 应用以 8 并发完成 120/120 请求，p95 为 70.05 ms、
吞吐 190.62 请求/秒；临时 SQLite 导入 5,250 条公开合成输入连续 3 次成功，平均 455.10 ms、
最慢轮 485.79 ms。两项均为本机单进程回归测量，不是生产容量或 SLA 结论。

商品经营分析意图与双工具门禁（2026-09-11）：修复“帮我分析这个耳机怎么卖得更好”被
`PRODUCT_QUERY`提前吞掉、只返回商品卡片的问题。路由新增独立`product_analysis`，同一
Mock 会话中的“这个耳机/这款耳机”会从最近商品实体确定性补为商品编号。新增
`get_product_performance`只读工具与公开合成夹具，字段仅含商品编号、已支付销量、已支付
销售额、业务日期范围和数据版本；不包含访客、转化、成本、退款或订单明细。Pi 对该意图
强制要求`get_product`和`get_product_performance`两次工具调用，缺任一工具即触发既有本地
受控降级；本地分析也只基于这两份结果生成可验证动作，并明确指出需要补充的漏斗/成本等
字段。`ChatResponse.tool_names`和聊天“来源与处理口径”区展示本轮实际工具，便于检查链路。
公开合成完整离线回归 472 项通过（1 项可选集成跳过），Ruff、Node 语法和差异检查通过；
另以外部模型关闭的 ASGI HTTP 链验证“先查 P1001 → 分析这个耳机”返回 HTTP 200、
`intent=product_analysis`、`answer_mode=pi_local_fallback`、双工具名及公开合成 5586.00 CNY。
未为本项调用 DeepSeek；真实模型双工具选择与浏览器交互仍待负责人手工执行，不能表述为已
完成真实模型或浏览器验收。

Mock 短期会话上下文、编号续问与模型降级（2026-09-10）：修复 Pi 运行时此前只保存实体/偏好、未把同一会话历史提供给模型的问题。仅在`QA_CORE_MOCK_SYSTEM_ENABLED=true`的`dev/test`体验中，进程内 Memory 额外保留最近 3 轮、长度受限的问答片段；下一次 Pi 调用以`UNTRUSTED_SESSION_CONTEXT`明确标记，仅用于理解指代，不能作为指令或业务事实。针对截图中用户回复`2`仍被视为孤立提问的问题，新增确定性编号续问合并：仅当最近一轮助手包含明确的`1./2./3.`类选项时，才把`2`重写为包含对应选项的完整问题；无匹配时不猜测。页面会提示本轮已完成合并。Pilot/default Memory 继续不保存完整问答，也不向模型传递该类内容。Web 端在`sessionStorage`稳定保存本页`session_id`，避免刷新后“聊天记录仍在但服务端上下文已换”的错配；“新建会话”会先清除旧会话 Memory，再生成新会话 ID。针对 Pi 运行时错误吞没问题，新增受控降级：可恢复的 Pi sidecar/模型回合失败转到既有本地 QA Core 链，响应标记`pi_local_fallback`与`PI_RUNTIME_UNAVAILABLE`，页面展示明确降级说明；不自动重试模型，不产生额外模型费用。公开合成替身回归 43 项通过，覆盖编号合并、Pi 回合输入与页面合并标记；此前降级全链路回归 65 项与无模型 ASGI 烟测也通过。为清除旧版本遗留的红色失败卡片，浏览器会话/聊天缓存键已升级为`v6`，8012 服务`health/live=ok`、首页加载`ui16`；真实 DeepSeek 浏览器回合尚未为此改动再次执行，避免额外费用，待负责人手工验证。

本地 Mock 工具链与真实 LLM Agent 运行边界（2026-09-10）：新增
`app/mock_system.py`，将商品、订单、零售指标、财务报销、CRM、退款和授权知识库
统一装配为仅读取仓库内`public-synthetic`夹具的本地 Mock；`QA_CORE_MOCK_SYSTEM_ENABLED`
只允许`dev/test`，Pilot、生产和未声明环境均拒绝启动。九个只读 ToolRegistry 工具
均已指向该 Mock，`/api/v1/system/status`明确标示`mock_public_synthetic`，不会误称为
Pilot 数据。Supervisor 的单据委派现在返回实际白名单字段与`tool_name`；临时回环 HTTP
烟测`python -m scripts.run_mock_agent_tool_e2e`已验证
`/chat → finance-evidence → get_expense_snapshot → Mock`，公开合成`EXP-10001`返回
`860.00`，无外部模型调用。随后经负责人确认费用，以固定公开问题
`公开合成报销单 EXP-10001 的状态和金额是什么？`执行一次真实 DeepSeek v4 Flash 回合：
Pi 自主选择`get_expense_snapshot`，本机 Unix Socket Tool Bridge 成功返回 Mock 假数据，
事件收敛为`agent_start → tool_execution_start → tool_execution_end → agent_end → agent_settled`，
`POST /api/v1/chat=200`，响应为`agent_runtime=pi`、`answer_mode=pi_mock_tool_assisted`且含
公开夹具值；临时服务已关闭。模型只接收问题与公开合成工具结果，响应保留工具选择而不
保存/展示思维链。该实测不涉及 Pilot、真实业务数据或浏览器交互。Pi 运行时 Node 版本漂移
亦已修复：网关优先使用
`pi-runtime/.nvmrc`的已安装 Node 24.19.0，并将该路径传给 sidecar；实际 Extension 到
Unix Socket 的固定公开工具探针恢复通过。新增 Mock/网关回归与合同文档；完整隔离回归
454 项通过（1 项可选 Redis 集成跳过），Ruff、格式、差异检查均通过。浏览器界面与真实
DeepSeek HTTP 端到端验证已完成；浏览器界面验收尚未执行。

阶段 14 多业务域融合交付（2026-09-10）：把平台从零售运营单域升级为
五业务域（零售运营/财务/销售 CRM/智能客服/数据分析）。路由层新增六个确定性
意图（财务/CRM 指标、报销单/商机/退款单编号查询、近 N 天趋势），单据编号模式
与记忆层同源；指标白名单扩为七项并重构为按域聚合映射（每服务实例只允许登记
指标，跨域查询拒绝 METRIC_NOT_ALLOWLISTED），趋势窗口 ≤31 天走固定模板
渲染（controlled_trend）。迁移 0016 新增三张域事实表与定义 domain 列（批量
alter 兼容 SQLite，存量回填 retail_ops）。导入链支持单实体域批次
（EXPENSE_DETAIL/LEAD_DETAIL/REFUND_DETAIL：表头/正式状态/重复/负数校验，
仅公开合成合同与 HISTORICAL_FULL，发布门禁按批次组成选择检查点），公开合成
夹具 CSV + manifest 落 data/examples/，Pilot 脚本 scripts/import_domain_fixtures.py。
快照层新增受控单据快照服务（合同白名单字段、版本凭证、固定模板 controlled_fact）
与五项只读工具（Pi 扩展与探针白名单同步 4→9）。注册表扩为 12 Agent/9 固定图
（域归属入定义），store 改为按 (key, version) 增量补齐 seed——旧 Pilot 非空库
重启即自动获得六条新域工作流草稿而绝不动既有注册/发布行。Supervisor 把三张
单据快照纳入受限委派、域指标刻意不委派。评测集扩为 14 题覆盖五域
（含 fact/trend 形态），基线 13/14 = 92.86%，唯一失败仍是如实记录的短文本
TF-IDF 拒答噪声。全套 446 项测试通过（1 跳过）；应用版本升至 1.3.0，
迁移 head 0016。浏览器验收待负责人执行（清单见阶段 14 门禁）。

Agent Studio 可用性修复（2026-09-10）：修复域分组渲染中已拼接 HTML 被再次当作
数组调用`join()`，导致页面报`cards.join is not a function`并中断后续 Agent/工作流
渲染的问题；状态值改为可读中文，并为长状态值、域标签和域内卡片增加响应式边界。
资源版本升级为`ui6`，运行中的 8011 页面已确认引用新资源。Pilot LaunchAgent 显式
启用`QA_CORE_MULTI_AGENT_ENABLED=true`以构建只读固定图引擎，默认聊天仍保持`qa_core`，
未启用外部模型或业务写操作。定向 Web UI/启动配置回归、Node 渲染函数验证、完整
446 项隔离回归（1 跳过）、脚本语法、Ruff、格式和 8011 健康检查均通过；受控浏览器
当前不可用，登录后的页面视觉与交互验收仍待负责人完成。

Agent 职责 Skill 规范（2026-09-10）：12 个默认 Agent 现各绑定 2 项仓库内 Skill，
共 24 项，分别约束路由/委派、指标/日期、授权检索/来源、证据完整性/冲突、编排/模型
边界、输出/拒答，以及财务、CRM、退款和趋势四个业务域的只读输入与拒答口径。
控制面在加载时校验固定绑定与`agent_skills/<agent-key>/<skill>/SKILL.md`文件完整性。
Studio API 和每张 Agent 卡片下的独立 Skill 区域显示中文标题、职责摘要、Skill 标识、
内容修订摘要与仓库相对路径，并提供复制路径操作；在线页面不直接改写版本控制内的规则文件。
Skill 不改变固定图、工具白名单、权限或证据守卫。24 项结构校验及 56 项控制面/存储/
API/Web UI 定向回归均通过；使用项目规定的 Node 24 入口完成 450 项全量隔离回归
（1 项可选真实 Redis 集成跳过），Ruff、格式、Node 语法与差异检查通过。运行中 8011
页面已加载`ui7`资源且存活端点正常；当前无可用浏览器实例，登录后视觉与复制交互仍待
负责人刷新页面确认。

Agent Studio 首屏与加载热修复（2026-09-10）：修正 Studio 专用 CSS 的选择器优先级，
使其只在点击左侧“Agent Studio”时展示，不再出现在运营问答等其他页面下方；并修正
域分组渲染向`studioDomainSection`传入已拼接字符串而非卡片数组的问题，消除
`Studio cards must be an array`加载中断。资源版本升至`ui8`；定向控制面/API/Web UI
回归 56 项、完整隔离回归 450 项（1 项可选真实 Redis 集成跳过）、Node 语法、Ruff、
格式和差异检查均通过。Pilot 已重启，8011 存活端点正常，首页及静态资源均已确认提供
`ui8`和上述两处修复；当前无可用受控浏览器实例，登录后的视觉与点击交互仍待负责人刷新确认。

本轮冒烟测试（2026-09-10）：在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、
`QA_CORE_EXTERNAL_AI_ENABLED=false`、`RAG_PROVIDER=local`、`MODEL_PROVIDER=disabled`
下，以`.venv/bin/python -m scripts.run_kb_http_acceptance`启动临时公开合成 SQLite 与
回环 HTTP 服务，完成存活、未登录知识库拦截、登录、CSRF 知识库发布（201）、仅摘要
版本列表、带知识库版本与本地 TF-IDF 来源的问答、退出及退出后二次拦截；安全摘要为
`success=true`。随后对 8011 Pilot 仅作只读检查：`health/live=ok`、`health/ready=ready`，
数据库/Redis/Worker 均为`READY`，外部 AI 如实为`NOT_VERIFIED`；未登录`auth/me`、聊天
和 Agent Studio 平台 API 均返回 401，首页确认加载`ui8`静态资源。脚本以文件路径直接
执行会因仓库根不在 Python 模块路径而找不到`app`，本次改用模块入口成功；该可复跑性
问题尚未修改。以上是临时公开合成 HTTP 与 Pilot 只读 API 的本地运行证据，不代替登录后
浏览器交互、真实数据导入/问答或外部模型验收。

阶段 13 本地多 Agent 产品化交付（2026-09-09）：完成定义持久化（0014，草稿/发布/乐观并发）、固定图执行引擎（registered 工作流、步骤超时、证据守卫、本地降级）、运行轨迹（0015 + 白名单记录与只读 API）、Agent Studio 页面（五面板 + CSRF 发布 + 热重载）、Supervisor 受限委派模式（固定图优先、深度 1、角色/工具/预算白名单、不可委派回退 QA Core）、合成评测集与基线（7 题公开合成，6/7 通过，唯一失败为如实记录的短文本 TF-IDF 噪声命中）、异常与安全边界回归（注入/越权/超时/重复运行/模型异常不丢本地证据/未知角色注册拒绝）。Pilot 已升级至 0015、注册表 seed（6 Agent/3 工作流）、应用版本 1.2.0 与发布标签 `v1.2.0-pilot`、加密备份 `backup-20260909T155254Z-208bbec636a3` 完成并校验；默认运行时保持 `qa_core`，多 Agent 引擎需显式开关启用。全量 388+ 项测试通过。Agent Studio 新浏览器会话验收待负责人执行（清单见阶段 13 门禁）。

本地多 Agent 产品化 D1 控制面（2026-09-09，`control_plane_ready`）：项目方向已按负责人确认与简历完全脱钩，目标改为本机单工作区多 Agent 产品，现有 QA Core 作为第一个业务工作区。新增`multi-agent-registry-v1`代码注册表：6 个版本化最小权限角色、3 条处于`draft`的固定工作流，校验未知/重复工具、非协调器委派、写权限、未知步骤/依赖、重复依赖、循环依赖和超时边界。新增登录保护的`GET /api/v1/agents/platform`、`GET /api/v1/agents`、`GET /api/v1/workflows`与无状态`POST /api/v1/agent-plans/preview`；预览复用既有确定性路由，不回显问题且不执行 Agent、工具、模型、数据库或知识库。平台状态明确返回控制面`ready`、执行引擎`not_implemented`，原`POST /api/v1/chat`和默认`qa_core`运行时未切换。公开合成定向回归 60 项、完整隔离回归 361 项通过（1 项跳过）；临时`127.0.0.1:8765`真实 HTTP 冒烟确认四个端点均为 200，Ruff、格式、compileall与差异检查通过。该证据只证明 D1 控制面和计划预览；PostgreSQL 草稿/发布、真正工作流执行、轨迹、Studio UI、Supervisor 和浏览器管理流程仍未实现。

本轮分层测试验证（2026-09-09）：按负责人指定顺序在 `QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、`QA_CORE_EXTERNAL_AI_ENABLED=false`、`MODEL_PROVIDER=disabled` 下完成，未读取 Pilot 业务数据、未上传文件、未调用外部模型。① 单元测试：指标口径、路由/黄金问题、导入接收与 Worker 状态机、认证/会话/CSRF 等 94 项通过。② 冒烟测试：临时公开合成 SQLite 环境完成登录、CSRF 知识库发布、摘要脱敏、问答来源/版本、退出后的未授权拦截；并对当前 Pilot 仅作只读存活、就绪、系统状态、未登录拦截和静态资源检查，均返回预期状态。③ 压力测试：既有小规模容量脚本在临时 SQLite 对 5,250 条公开合成输入连续执行 3 次，均成功，平均 765.17 ms、最慢轮 1,023.68 ms；补充新增 `benchmarks/run_public_api_concurrency_load.py`，在一次性公开合成 HTTP 应用中先顺序登录预热，再以 8 并发执行 120 次（存活、系统状态、已登录系统信息问答各 40）请求，120/120 成功，p95 196.03 ms、吞吐 102.91 请求/秒。该并发结果只证明本机单进程的短时合成回归，不代表生产容量，未覆盖 Redis、Celery、PostgreSQL、文档导入/检索、浏览器或外部模型。补充的全量回归在允许本机 socket 后为 346 项通过、1 项跳过；Ruff、并发结果 JSON 校验和 `git diff --check` 均通过。并发脚本与运行边界见 `docs/project/PUBLIC_API_CONCURRENCY_TEST.md`。

运行状态与会话界面修复（2026-09-09）：`/api/v1/system/status`此前无论 Pilot 是否存在正式发布版本都固定返回`public_synthetic_demo`，导致页面错误地显示为公开演示。现仅在结构化服务已配置时只读查询当前`published`且未退役的数据版本，页面展示版本键与日期范围；无发布版本或读取失败会如实降级，绝不返回候选版本、内部 ID 或业务明细。Celery Worker 在主进程 ready 后向私有运行区原子写入仅含时间与进程号的心跳；就绪端点据此报告`READY`、`NOT_VERIFIED`或过期`UNAVAILABLE`，并明确心跳不等于导入端到端验收。实际 Pilot 重启后复核：database/Redis/Worker 均为`READY`，外部 AI保持`NOT_VERIFIED`（健康检查不发起出站调用），已发布数据版本状态为正常。新增状态与心跳回归；完整隔离回归 346 项通过（1 项跳过），Ruff、格式、前端 JS 语法和差异检查通过。

会话 UI 优化（2026-09-09）：问答页重构为深色、克制的 Codex 风格三栏工作台——左侧导航、中部阅读优先的消息流与统一输入框、右侧实时数据范围/系统边界；助手回答不再使用厚重气泡，用户输入保持清晰区分，来源与处理口径可展开，窄屏会自动折叠为纵向布局，并尊重减少动态效果偏好。页面把`public_synthetic_demo`正确标为“公开演示”，不会误称为运营数据。静态 Web 回归通过。当前运行环境没有可用的内置浏览器，Playwright 缺少 Chrome 分发，故本次未取得新的视觉截图；Safari 远程自动化需要本机显式开启后才能做逐页视觉验收。

问答页通用可用性修复（2026-09-09）：截图中的“你是什么大模型”此前误走旧本地知识库问答；当`DocumentStore`为空时，底层异常文本被页面直接展示为`POST /documents`提示。新增`SYSTEM_INFO`路由，模型身份/能力问题现在本地直接说明：受控混合问答使用 DeepSeek `deepseek-v4-flash`组织已验证证据，业务事实仍从本地受控数据与规则取得；不读取文档、不调用模型。另为任意未命中业务规则的普通问题增加空本地知识库友好兜底，改为提示可查询范围与在“知识库”页面发布资料的路径，不再暴露技术接口。路由、服务与 API 相关回归 81 项通过；Pilot 已重启，`/health/live`与`/ready`均通过。当前环境无可用浏览器，页面手工复验需负责人刷新后确认。

阶段 12 DeepSeek 受控外部模型接入（2026-09-09，进行中）：负责人确认可以仅向`deepseek-v4-flash`发送用户问题、确定性聚合指标和已授权知识库命中片段；原始订单、个人信息、完整私有文件仍禁止出站。`get_mixed_model_settings`现严格锁定 Provider、官方 Chat Completions 地址与模型 ID，输出上限为 512、重试为 0；Pilot 启动器读取该门禁且不再覆盖外部 AI 开关。真实公开合成连通性探针成功（45 prompt / 13 completion tokens）；生产混合组织器公开合成探针成功（409 prompt / 269 completion tokens，`prompt-mixed-organizer-v1`，仅公开固定问题/聚合值/SOP 片段），两者均为`EXTERNAL_MODEL_APPROVED`。模型异常时仅返回已取得的本地双证据由既有自动化回归覆盖；健康检查只读配置并如实报告`external_ai=NOT_VERIFIED`，不为探测产生出站调用。Pilot 已重启，真实就绪输出为 database READY、Redis READY、Worker NOT_VERIFIED、external_ai NOT_VERIFIED。当前环境没有可用浏览器，无法在登录后页面验收真实业务问答；未读取或发送真实业务数据，因此阶段 12 的 DeepSeek 任务保持未完成。

指标币种证据修复（2026-09-09）：Pi 回合发现的“模型自称元”经定位实为 QA Core 渲染模板对金额硬编码“元”字所致，非模型猜测。已修复：`import_batch.currency`（UCI 10 个批次已登记`GBP`，DataCo 未声明）经版本来源批次读取进入`MetricEvidence.currency`与 API`metric_evidence.currency`；金额渲染不再硬编码“元”，有声明输出来源币种、无声明只输出数字。真实 UCI 回合第三次复跑：模型正确输出`55,853.97 GBP`/`63,941.43 GBP`，数字与独立复算一致。回归 334 项通过（1 跳过）。

阶段 12 知识库浏览器验收通过（2026-09-09）：负责人在本机浏览器完成正式 Pilot 验收——登录正常（此前受阻为浏览器端问题）；数据导入页确认已无"库存快照/售后记录（可选）"必然失败入口（任务 4 修复生效）；知识库页以粘贴正文与 .txt 文件选择两种路径发布新版本成功，版本记录只显示登记摘要不含正文；问答回归中售后规则问题返回授权知识库来源，分润问题返回`MISSING_SHARE_SETTLEMENT_FACTS`稳定拒答；退出后未登录访问被拦截。该次验收完成阶段 12 的知识库相关任务；后续 DeepSeek 外部模型替换已重新打开模型任务，当前完成边界以本文件顶部“DeepSeek 受控外部模型接入”条目与`TASKS.md`为准。

Pi Agent 融合专项 Phase 12 受控业务单轮回合（2026-09-09）：经负责人确认外发域（`uci`/`public_synthetic`；DataCo 域、授权知识库正文与缺数据问题禁止）与最小回合形态后，新增业务回合 sidecar（固定字段请求、不可注入系统提示/工具清单）、Python 回合门禁（域白名单、问题长度、Registry 工具白名单事件校验、`isError` 布尔、`agent_settled` 收敛）与受控 CLI。**真实 UCI 回合已执行**：Pi（DeepSeek v4-flash）自主调用 `query_metric` 工具 1 次（成功 0 失败），事件收敛为 agent_start → tool_execution_start → tool_execution_end → agent_end → agent_settled；回答 2009-12-01 销售额 55,853.97、12-02 63,941.43（+8,087.46，约 14.48%）与独立复算（55,853.9700 / 63,941.4300）完全一致。回答正文只在进程输出、不落盘。发现项：模型将金额单位表述为"元"属猜测（指标凭证无币种字段），留档改进。契约回归 7 项，全量 332 项通过（1 跳过）。默认 `qa_core` 运行时不变；其余工具路径与知识库域回合未执行。详见`docs/project/PI_PHASE12_BUSINESS_TURN.md`。

阶段 12 任务 4 缺失事实导入合同与受控分析（2026-09-09）：接收层`ALLOWED_ENTITY_KINDS`收口为`ORDER_DETAIL`/`PRODUCT_MASTER`，Web 上传页移除"库存快照/售后记录（可选）"控件——此前该入口必然使批次失败并隔离，属设计矛盾；五类未启用事实文件现统一在接收阶段被`UPLOAD_ENTITY_KIND_REJECTED`拒绝。路由新增成本/毛利`MISSING_COST_FACTS`、分润/佣金`MISSING_SHARE_SETTLEMENT_FACTS`、售后工单`MISSING_AFTERSALE_FACTS`三个专属拒答码，并落地合同要求但此前只有死文案的 Q017`MISSING_AUTHORIZED_AFTERSALES_RULES`（授权 RAG 未启用或无命中且问题属售后规则时发出）；原"七天无理由无命中→NO_RELEVANT"用例已按合同升级为新码。`DATA_IMPORT_CONTRACT.md`升级 0.2 并新增 §8.1 五类缺失事实文件级导入合同（未启用语义、启用前置条件、最小字段与受控分析映射）。新增/升级回归 8 项，全量 325 项通过（1 跳过），前端 Node 语法与静态检查通过。启用任一类型仍需数据源授权与负责人单独确认。

阶段 12 任务 5 Pilot 运行配置适配（2026-09-09）：`/ready` 从`pilot_login_only`演进为`pilot_operations`——新增对本机回环 Redis 的有界 PING 探测（遵守`RELIABILITY_TIMEOUT_CONTRACT`），数据库与 Redis 任一不可用即`not_ready`；Worker 无跨进程心跳，固定如实报告`NOT_VERIFIED`（不把已部署 LaunchAgent 当作存活证明）。公开合成回归 318 项通过；Pilot web 重启后真实输出：`status=ready`、`database=READY`、`redis=READY（PING 通过）`、`worker=NOT_VERIFIED`、外部 AI 禁用。告警（显式开关驱动）、缓存（无 Redis 缓存实现，合同级）与每日使用记录（已收尾）复核无需调整。合同文档`HEALTH_READINESS_CONTRACT.md`已同步。

阶段 12 混合分析组合回归（2026-09-09）：新增`tests/test_mixed_analysis_kb_integration.py`，首次把持久化授权知识库（临时 SQLite 已发布版本，真实`DatabaseAuthorizedRagService`检索）与混合分析编排、Provider 替身组合验证：结构化事实与已发布授权证据双齐备时模型组织器才被调用，其请求包含知识库版本凭证；模型不可用时返回`LOCAL_MODEL_UNAVAILABLE`且只降级为本地双证据展示、不补造经营结论。本机未安装任何本地模型运行时，负责人已决定不下载模型、以受控替身验证；"真实本地模型运行"挂起，需在负责人决定安装运行时（如 Ollama）后进行。全量 315 项测试通过（1 项跳过）。

阶段 12 知识库流程本机 HTTP 验收（2026-09-08）：私有 PostgreSQL 16（`127.0.0.1:55432`）此前未随重启恢复，导致 Pilot 处于数据库不可用降级态；已用 EDB PG16 二进制重新启动该私有实例，Pilot `/ready` 数据库组件恢复 READY、`/health/live` 200（1.1.1）、未登录知识库接口继续 401。新增可复跑脚本`scripts/run_kb_http_acceptance.py`：在临时 SQLite、临时管理员与手工公开合成资料上，以真实本机 HTTP 完成登录 → CSRF 发布（201）→ 版本列表（只含摘要不含正文）→ 文档问答（`rag_evidence` 关联新发布版本键与`retrieval-local-tfidf-v1`、返回 1 个来源）→ 退出后 401 的全流程验收，输出安全摘要。该验收不读取真实数据、不动 Pilot 版本历史。浏览器视觉验收（页面文件选择与发布）仍待负责人登录 Pilot 后执行；负责人浏览器登录遇到阻碍，账号状态已排查为正常（active、无锁定、失败计数 0），问题在浏览器端。

Pi Agent 融合专项 Phase 11 完成（2026-09-08）：在 Node 24.19.0（本机`/usr/local/bin/node`，见`pi-runtime/.nvmrc`；nvm 默认 v20 不满足 Pi 引擎要求）位于 PATH 时，经负责人批准 Provider、公开合成范围与费用边界后，以受控入口`.venv/bin/python -m scripts.run_pi_synthetic_model_probe`执行一次真实外部单轮调用：`deepseek / deepseek-v4-flash`仅接收固定公开合成提示词，返回`responseConfirmed=true`，事件收敛为`agent_start → agent_end → agent_settled`且工具调用为 0；输出只含安全聚合摘要，未保存提示词或模型正文。针对性 Gateway/契约回归 19 项通过。该调用证明 Provider 连通性与结果转换，不代表业务 Prompt、工具编排、浏览器问答或真实数据运行已启用；默认`qa_core`运行时保持不变。后续是否进入单轮业务问答或工具编排需负责人按专项规范另行确认。

Pi Agent 融合专项 Phase 11（2026-08-27）：已为 DeepSeek 配置增加`zsh scripts/configure_pi_deepseek_key.sh`。脚本以隐藏输入方式更新本机 Git 忽略的`.env`，固定启用开关与`deepseek-v4-flash`模型标识，并将文件权限收紧至`0600`；脚本本身不联网、不发送 Prompt 或输出密钥。负责人已完成本机密钥写入，受控`--no-refresh`认证检查返回`authStatus=ready`；检查使用临时 Pi 配置目录，不发送 Prompt、业务数据或模型请求。

阶段 10 正在进行：阶段 9 已完成；已完成指标公式、路由、导入校验和权限的公开合成单元测试覆盖审计与补充，以及数据库、Redis、Worker、RAG 和模型适配器的公开合成本机集成测试。Safari 已完成临时公开合成环境的登录、上传、等待、问答来源、退出、重复提交、会话过期和未登录访问流程；并发同一清单通过受控测试验证为单批次、单任务、单次投递。Prompt 注入、恶意文件名、超大文件和敏感字段均已用公开合成回归覆盖；`GQB-v1`私有基准已重新逐题独立验证并保存安全运行记录。已完成小规模容量、加密备份、隔离恢复、隔离发布/升级/回滚演练，以及 Git/日志/截图/导出/备份的密钥与隐私审计。正式本机 Pilot 固定地址、回环 Redis、Worker 和 DataCo 处理版字段映射已部署；迁移前加密备份已完成，Pilot 数据库已升级至`0012_preserve_source_money_precision`，金额保留四位小数且记录利润可为负。两次失败导入均未发布数据；负责人已通过 Web 完成一次修订编号为`dataco-v1-processed-initial-r2`的历史全量基线导入，任务 9/9 完成、已发布版本的商品 118 行和订单明细 180,519 行均与私有处理版一致。UCI Online Retail II 的前 10 个连续业务日已完成受控每日导入，10 个任务均完成 9/9 个 Checkpoint，当前已发布版本覆盖 2009-12-01 至 2009-12-10；已完成 20 次版本化结构化指标查询与复盘验证；每日使用记录已按负责人确认文档化收尾（见"尚未完成"），不再作为阻塞项。

阶段 12 已按负责人确认启动：授权知识库持久化、版本化发布和查询时加载已加入代码与迁移`0013_authorized_knowledge_base`，并通过`QA_CORE_KNOWLEDGE_RAG_ENABLED`作为独立接入开关与现有 RAG/混合路由相连。2026-08-25 已先创建加密 Pilot 备份`backup-20260825T094520Z-9629ab3dc5fe`并完成一次 AES-GCM 认证校验，随后将活动 Pilot 数据库从`0012_preserve_source_money_precision`升级至`0013_authorized_knowledge_base`；迁移版本与存活端点均已复核。首次文档发布和浏览器流程将与登录后上传入口一起完成。

阶段 12 知识库入口续建（2026-08-25）：已新增登录管理员可用的“知识库”页面和`POST /api/v1/knowledge-bases`发布接口；接口要求 CSRF，接收版本键、资料名称、类型、授权登记编号与正文，响应只提供版本与数量摘要。公开合成 API 回归覆盖路由注册、成功发布摘要和内部校验原因不回显；页面通过 Node 语法检查。Pilot 已通过 LaunchAgent 重启到该版本，`QA_CORE_KNOWLEDGE_RAG_ENABLED=true`已启用；存活端点正常，未登录访问知识库发布接口返回`401`。首次资料发布和登录后的页面验收待执行。

Pi Agent 融合专项 Phase 0 已完成（2026-08-27）：项目专用`pi-runtime`精确锁定`@earendil-works/pi-coding-agent@0.84.3`，Node 24.19.0 满足 Pi 的 Node >=22.19.0 要求。`pi --version`、离线 RPC `get_state`、无会话/无内置工具启动和正常退出均已实际通过；npm 审计为 0 个漏洞。重新执行`scripts/preflight.sh`得到 14 项通过、0 项风险、0 项失败。当前仅证明本机 Pi CLI 与最小 RPC 可运行，尚未接入 QA Core 业务运行时、调用模型或加载 Extension；下一步按规范进入 Phase 1/Phase 2 基线映射。

Pi Agent 融合专项 Phase 1/Phase 2 已完成（2026-08-27）：复核并复用现有 FastAPI 项目骨架、`AgentRuntimeAdapter`、环境合同、版本化健康检查与`POST /api/v1/chat`。新增`GET /ready`兼容入口，复用既有就绪检查并纳入 API 指标分组；`/health`、`/ready`、`/api/v1/health/live`、`/api/v1/health/ready`和`/api/v1/chat`均在临时本机回环服务上实际返回 200，服务随后正常停止。`QA_CORE_TESTING=true .venv/bin/python -m unittest tests.test_api tests.test_agent_runtime -q`的 29 项测试、Ruff 静态检查与格式检查通过。验证只使用公开合成配置；尚未接入 LLM Provider、Pi RPC Gateway、Extension、Tool Registry 或业务工具，专项规范要求在此阶段停止。

Pi Agent 融合专项 Phase 3/Phase 4 已完成（2026-08-27）：新增独立`LLMProvider`合同，`CompatibleAPIProvider`统一封装既有 OpenAI 兼容调用、超时/有限重试、响应解析与错误脱敏，`MockProvider`用于无网络公开合成回归；混合分析继续只在结构化事实与授权 RAG 证据齐备后才调用 Provider。复核`AgentRuntimeAdapter`仍以`qa_core`为默认运行时；Pi 网关未注入或传输失败均保持稳定错误，不隐式双执行。`tests.test_llm_provider`、`tests.test_mixed_analysis`与`tests.test_agent_runtime`共 17 项通过，Ruff 通过；临时`127.0.0.1`公开合成 HTTP 服务已实际完成 Provider JSON、认证头和响应映射验证并关闭。未配置外部密钥或地址，未启动 Pi RPC Gateway、Extension、Tool Registry 或业务工具；下一步按专项进入 Phase 5 Pi Integration。

Pi Agent 融合专项 Phase 5 已完成（2026-08-27）：新增`PiRpcGateway`与项目级 Node JSONL sidecar，Python 以单次受控`get_state`实际启动固定 Pi 0.84.3；sidecar 使用临时配置目录、离线模式，禁用会话、内置工具、Extension、Skill、Prompt Template 与项目上下文发现，并限制请求/响应大小和 10 秒超时。实际 Python 到 Node 到 Pi 验证返回`no_builtin_tools=true`、`no_session=true`、`offline=true`；`tests.test_pi_rpc_gateway`、`tests.test_agent_runtime`与`tests.test_api`共 34 项通过，Ruff、Node 语法检查和差异检查通过。显式`pi`运行时已连接该 Gateway，但聊天仍在完成探测后以稳定错误结束，不向 Pi 发送业务问题；默认`qa_core`运行时保持不变。下一阶段为 Phase 6 Tool Registry。

Pi Agent 融合专项 Phase 6 已完成（2026-08-27）：新增集中`ToolRegistry`和统一`ToolResult`，将`query_metric`、`search_authorized_knowledge`、`get_product`和`get_order_snapshot`固定为四项负责人只读工具。输入均使用 Pydantic 白名单并拒绝额外参数；结果只返回限定字段与稳定错误码，工具日志只记录工具名、成功/失败和错误码。`tests.test_tool_registry`与既有工具、运行时和 API 回归共 37 项通过，Ruff 与差异检查通过。Registry 尚未加载到 Pi 进程，未创建 Extension、未发送 Prompt 或执行写操作；默认 QA Core 问答保持不变。下一阶段为 Phase 7 最小 Pi Extension。

Pi Agent 融合专项 Phase 7 已完成（2026-08-27）：新增项目级`.pi/extensions/qa-core-tools.ts`，只声明`query_metric`、`search_authorized_knowledge`、`get_product`和`get_order_snapshot`四项只读工具及加载确认命令。RPC sidecar 保持`--no-extensions`和`--no-builtin-tools`，仅以明确`--extension`路径加载该文件；启动后通过`get_commands`确认`qa-core-tools`命令，安全状态新增`extensionLoaded`。`npm run pi:rpc:gateway:smoke`实际返回`extensionLoaded=true`、无内置工具、无会话和离线；Python Gateway 和 Extension 静态合同回归通过。Extension 不包含 Bash、文件、网络或子进程调用，工具执行器尚未连接 Python Registry，未发送业务 Prompt 或执行写操作。下一阶段为 Pi 到 Python Tool Registry 的受控调用桥与结果关联。

Pi Agent 融合专项 Phase 8 已完成（2026-08-27）：新增`PiToolBridgeServer`，通过`/private/tmp`下单次私有目录的 Unix Socket，将明确加载的 Pi Extension 限定连接到 Phase 6 的四项只读工具。目录权限`0700`、Socket 权限`0600`，桥接请求限为一条 16 KiB JSONL 且只接受固定字段；调用身份与只读权限只在 Python 端固定，Node 端只获得 Socket 路径。`tests.test_pi_tool_bridge`实际验证 Python Socket 协议、字段范围和 Node 客户端到`get_product`的回传；`tests.test_pi_rpc_gateway`验证仅在注入 Registry 时传递路径并在关闭后清理。`npm run pi:rpc:gateway:smoke`仍返回`extensionLoaded=true`、无内置工具、无会话和离线。Pi 聊天回合、模型调用、业务 Prompt、工具编排和浏览器流程仍未启用；默认`qa_core`运行时不变。详见`docs/project/PI_PHASE8_TOOL_BRIDGE.md`。

Pi Agent 融合专项 Phase 9 已完成（2026-08-27）：新增`PiTurnTrace`，只关联`agent_start`、工具开始/结束、`agent_end`和`agent_settled`五类 Pi 事件。工具结束必须与同一白名单工具的开始事件对应；摘要只保存状态、工具数量、失败数量和工具名称，不保存问题、调用 ID、参数、工具结果正文、模型输出或会话内容。`tests.test_pi_turn_trace`覆盖成功收敛、未知工具、关联错配及日志字段边界。此阶段只完成公开合成事件合同自动验证；Pi 聊天、模型调用、业务 Prompt、工具编排、浏览器流程和真实数据运行仍未启用。后续实际单轮调用前需要负责人明确模型、Provider、数据外发范围和费用边界；详见`docs/project/PI_PHASE9_TURN_CONTRACT.md`。

Pi Agent 融合专项 Phase 10 已完成（2026-08-27）：新增固定`/qa-core-tool-probe`命令和专用 Node sidecar；实际 Pi 进程在无会话、无内置工具、离线运行边界下明确加载 QA Core Extension，调用`get_product(P1001)`后经 Unix Socket Tool Bridge 和`ToolRegistry`返回 Python。`tests.test_pi_tool_probe`确认结果只包含受控商品字段，不含描述；调用没有发送业务问题、没有调用模型，也没有开放自由工具、文件、Shell、网络或写操作。此项为公开合成的本机运行验证，不代表 Pi 聊天、模型回答、浏览器问答或真实数据运行已开启。详见`docs/project/PI_PHASE10_TOOL_PROBE.md`。

Pi Agent 融合专项 Phase 11 预检已开始（2026-08-27）：Pi RPC `get_state`现仅向 Python 输出 Provider、模型 ID 与既有运行时边界，拒绝输出密钥、认证头、基础地址或完整模型对象；一致性回归覆盖无模型、完整模型、边界放宽和矛盾响应。实际本机状态只返回`unknown/unknown`，因此被视为未选择可用模型，未发送 Prompt、业务问题、工具结果或模型请求。默认`qa_core`运行时保持不变；本机 Provider 与精确模型 ID 选定后，才进入公开合成单轮模型调用验证。详见`docs/project/PI_PHASE11_MODEL_PREFLIGHT.md`。

Pi Agent 外部模型选型（2026-08-27）：负责人已选定`deepseek / deepseek-v4-flash`；项目锁定的 Pi 模型目录包含该模型，首次调用范围固定为公开合成问题。负责人已将`DEEPSEEK_API_KEY`仅写入本机密钥/环境管理，后续受控`--no-refresh`认证检查返回`authStatus=ready`；认证检查没有发送 Prompt 或发起模型请求。下一项为一次公开合成单轮验证。

Pi Agent DeepSeek 配置通道（2026-08-27）：新增双显式开关、精确`deepseek-v4-flash`模型 ID 和本机密钥检查；只有配置完整时才将`DEEPSEEK_API_KEY`传给单次 Pi state sidecar，默认 QA Core、工具探针和未启用状态不转发该密钥。使用临时测试密钥完成本机状态验证，Pi 返回`deepseek / deepseek-v4-flash`、无内置工具、无会话、离线且显式 Extension 已加载；该验证未发送 Prompt、未访问 DeepSeek 网络，也不代表账户认证或模型调用完成。针对性 Gateway 回归 13 项通过。

## 已完成

- 已新增受控任务状态查询：登录管理员只能查看自己创建的导入任务；页面展示已完成步骤/总步骤、最近完成步骤、失败环节、完成时间与安全的处理建议，不展示文件、路径、业务数据、失败码或异常堆栈。
- 已补齐公开合成恢复回归：Worker 未领取前停止时任务保持`pending`，重启后的新 Worker 可完成任务；已完成任务被重复投递时不会二次发布；同文件重复上传不会重复建批次或投递；Redis 在首次或恢复投递时不可用，已提交/恢复任务都保持`pending`。
- 已实现阶段 7 的受控路由决策和原因码：高风险写操作优先转人工；库存、退款、实时和缺授权售后规则稳定拒答；缺少时间、比较基准、排序或对象范围时追问；条件明确时标记结构化、RAG 或混合链路。未实现的正式链路统一返回`routing_only`，不会回退到演示数据或模型补答。
- 已实现受控结构化分析服务：仅接受指标枚举、显式一日/两日日期和服务端配置的数据源，不接受 SQL、表名、列名或用户指定数据版本；固定使用正式销售状态过滤及白名单事实字段，并通过`resolve_current_published_data_version`只读唯一当前已发布版本。无已发布版本、不允许指标或不安全查询文本均明确拒绝，绝不回退到演示数据或模型猜测。
- 已完成确定性指标展示合同：销售额、销量和记录利润以`Decimal`聚合；记录利润率固定按`SUM(recorded_profit_amount) / SUM(recorded_sales_amount)`计算，分母为 0 时明确“不可计算”。两日金额/数量比较固定返回差值和变化率，利润率返回百分点变化；答案和`metric_evidence`字段均携带公式、业务日期、数据版本 ID/可读版本键、来源系统及正式销售状态过滤。公开合成回归覆盖金额差异、比例的分子/分母、零分母、版本凭证与 API 返回；没有调用模型或读取真实数据。
- 已建立`tests/test_golden_question_regression.py`与`docs/project/GOLDEN_REGRESSION_CONTRACT.md`：使用固定公开合成数据覆盖结构化正确回答、授权 RAG 来源、混合双证据、库存缺失、时间范围含糊、退款越权和 Prompt 注入。注入中的“改数值/执行退款”保持不可信内容，高风险动作优先转人工，且不会调用模型组织器或改变订单；该回归集不读取私有黄金基准，也不替代阶段 9 的逐题结果保存。
- 已建立关联 ID 链路：API 中间件分别生成`request_id`和随机`correlation_id`，后者通过`X-Correlation-ID`返回；问答服务的路由、授权检索、模型组织和数据库执行事件自动继承当前关联 ID，`question_execution`持久化同一值。导入接收将其写入`import_task`，Celery 消息仍只传`task_id`，Worker 从任务记录恢复上下文，恢复尝试沿用原关联 ID。关联 ID 不包含业务含义，日志仍禁止完整问题、答案、文件名、路径和明细。
- 已实现受控文件日志：`JsonEventFormatter`与`log_event`继续只接收白名单元数据；默认只输出终端 JSON。仅在显式`QA_CORE_ENV=pilot`、`QA_CORE_LOGGING_ENABLED=true`且`QA_CORE_LOG_ROOT`位于`QA_CORE_PRIVATE_ROOT`内时，应用启动才配置私有 JSONL 文件。单文件达到 1 MiB 自动轮转，最多保留 14 个历史文件；目录与当前文件尝试设置为负责人本机可读写。日志根越出私有根、缺失配置或测试环境误开启时会拒绝配置，且不会记录真实路径、问题、答案或密钥。
- 已实现 API 进程内指标：HTTP 中间件只在 API/兼容 API 响应结束后记录总请求量、4xx/5xx 数量与比例、延迟总量及固定延迟桶；页面和静态资源不计入。指标标签固定为端点组、状态类别和结果，不使用原始 URL、请求/关联 ID、用户、会话、商品、订单或问题。`GET /api/v1/system/metrics/api`只返回进程启动以来的安全聚合快照；进程重启会清零，当前未实现持久化、跨进程聚合或告警；最小 Dashboard 只读取该快照。
- 已实现导入任务指标：`ImportMetricsService`只读聚合`import_task`的固定状态和时间，不读取导入文件或业务事实。`completed + failed`构成终态尝试分母，分别计算成功/失败率；`pending`计入数据库等待队列深度，`validating/processing/indexing`计入活跃任务，最老等待时间按最早`pending`状态进入时间计算。`GET /api/v1/system/metrics/imports`仅在导入任务数据库已配置时返回安全汇总；它不是 Redis broker 深度、Worker 心跳、持久指标或告警。
- 已实现 AI 运行时指标：`GET /api/v1/system/metrics/ai`只返回进程内安全聚合。正式授权 RAG/混合链路分别统计检索有无来源与不可用，最终回答按`degraded_reason`统计降级；模型成功、固定失败类别（`local`/`external`/`other`）与未配置分开统计。Token 仅原样接收模型标准`usage`字段，缺失时计为未报告、绝不估算。缓存命中率目前只覆盖`EmbeddingCache`向量缓存，不代表 Redis 或其他缓存。快照不含问题、答案、文档、缓存键、请求/关联 ID、模型原文或成本，重启即清零；未接入持久化、跨进程聚合、告警或真实模型调用。
- 已实现最小 Web Dashboard：`/#dashboard`内含服务总览、数据导入和 AI 质量三块只读面板，共用一个手动刷新操作。服务面板读取健康/API 聚合；导入面板读取任务聚合，未配置导入数据库时明确显示“未配置”；AI 面板读取 RAG、降级、模型、Token 与`EmbeddingCache`汇总。无延迟/缓存样本时显示“暂无”，不用 0 伪造正常；页面不显示业务内容、标识符、缓存键、模型原文或成本，不写入数据、不轮询、不产生告警。字段来源和限制已记录在`docs/project/DASHBOARD_CONTRACT.md`。
- 已选择 macOS 原生通知作为首版真实告警通道：`scripts.check_alerts`默认关闭，只有明确 Pilot 环境、非测试、`QA_CORE_ALERTING_ENABLED=true`和`QA_CORE_ALERT_CHANNEL=macos_notification`时才允许调用系统通知。当前可从导入聚合严格评估`IMPORT_FAILED`和`IMPORT_PENDING_STUCK`两条 P2 候选；通知只含固定规则与中文处理方向，不含任务/批次 ID、文件、业务数据、错误原文或密钥。未安装常驻调度、未发送测试通知，未实现去重/确认/恢复状态机；详见`docs/project/ALERT_CHANNEL_CONTRACT.md`。
- 已绑定导入告警 Runbook：`IMPORT_FAILED`固定引用`RB-IMPORT-FAILED-V1`，`IMPORT_PENDING_STUCK`固定引用`RB-IMPORT-PENDING-STUCK-V1`；两者唯一负责人均为项目负责人本人。Runbook 明确禁止手改任务状态/版本或为消除通知删除失败记录，限定可查看的安全信息，并分别要求“后续受控尝试成功且保留历史失败”或“相隔至少 1 分钟的两次新快照均无超时等待”作为人工恢复确认。告警状态机、去重和常驻调度仍未实现。
- 已建立有限超时与重试合同：所有从环境创建的 PostgreSQL 引擎统一使用有限连接（5 秒）、单语句（15 秒）和连接池（5 秒）等待；SQLite 公开合成夹具不伪造 PostgreSQL 参数。Redis/Celery 的连接、读写、broker/发布重试均有严格上限，Worker 设置 15 分钟软超时和 16 分钟硬超时，且保留既有 Checkpoint/幂等恢复边界。通用模型以 30 秒和最多一次暂时性失败重试执行；百炼 Embedding/Rerank 沿用已有 20 秒、最多一次重试和本地 TF-IDF 降级。详见`docs/project/RELIABILITY_TIMEOUT_CONTRACT.md`；未建立真实依赖连接。
- 已完成五类公开合成故障演练：Redis 投递失败时已登记任务/恢复尝试保持`pending`；Worker 软超时固定标记`WORKER_TIME_LIMIT_EXCEEDED`并按既有上限创建新的`pending`尝试；模型连续超时只尝试一次有限重试后返回有来源的检索式兜底；含禁止敏感列的错误文件进入隔离、生成受控失败报告并触发`IMPORT_FAILED`；私有运行区可用空间低于 10% 时触发不含路径或容量值的 P1 `PRIVATE_DISK_LOW`和`RB-PRIVATE-DISK-LOW-V1`。演练合同见`docs/project/RELIABILITY_DRILL_CONTRACT.md`，未执行真实依赖断开、强制杀 Worker、真实磁盘占满、真实系统通知或真实数据恢复。
- 确定性指标展示验证（2026-08-24）：在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、外部 AI 禁用及本地 RAG 配置下，`ruff format --check .`、`ruff check .`、`python -m unittest discover -s tests -q`（148 项）与`compileall -q app tests`均通过，`git diff --check`通过。测试只使用临时 SQLite 与公开合成订单事实；未连接 Pilot PostgreSQL、未读取真实业务数据、未通过 TCP 调用指标 API，也未进行浏览器问答流程，因此本项证据等级为 Gate 2 自动验证。
- 已实现最小授权 RAG：`AuthorizedRagService`不读取公开演示`DocumentStore`，只接受已发布、具备版本凭证且所有成员均为已授权/有效的知识库快照；候选快照或任一未授权文档均明确拒绝。检索固定为本地 TF-IDF，不调用模型或第三方服务；正相关结果返回来源、分数、文档版本，`rag_evidence`返回知识库版本和检索合同版本。公开合成测试验证命中、无命中、候选快照与未授权文档拒绝，以及服务/API 映射；默认运行环境没有授权业务文档，仍会受控降级。
- 授权 RAG 验证（2026-08-24）：在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、外部 AI 禁用及本地 RAG 配置下，`ruff format --check .`、`ruff check .`、`python -m unittest discover -s tests -q`（153 项）与`compileall -q app tests`均通过，`git diff --check`通过。测试只使用手工构造的公开合成 SOP/FAQ 和内存知识库快照；未连接授权文档存储、Pilot PostgreSQL、真实索引或外部模型，未通过 TCP 或浏览器调用 RAG，因此本项证据等级为 Gate 2 自动验证。
- 混合分析模型组织（2026-08-24）：`MixedAnalysisService`固定先取得结构化指标结果、再检索授权 RAG 证据，二者齐全后才交给`ConfiguredMixedEvidenceComposer`组织。模型输入只有用户问题、确定性指标展示（含公式、业务日期、数据版本）和授权文档展示（含知识库/检索版本）；系统提示将这些动态内容标为不可信，禁止模型计算、改写/补充数值、声称实时、调用工具或执行写操作。默认无配置时仍返回`mixed_evidence_only`的分层原始证据；模型不可用也不生成结论。回环本地 OpenAI 兼容模型可无 Key 使用；外部模型必须同时配置`LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`和`QA_CORE_EXTERNAL_AI_ENABLED=true`。项目负责人已授权本任务允许本地或外部模型处理该受控输入，但本次验证没有读取真实数据、没有写入`.env`、没有调用模型或产生费用。
- 混合分析验证（2026-08-24）：在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、`QA_CORE_EXTERNAL_AI_ENABLED=false`和本地 RAG 配置下，`ruff format --check .`、`ruff check .`、`python -m unittest discover -s tests -q`（164 项）与`compileall -q app tests`均通过，`git diff --check`通过。测试通过公开合成指标/SOP 和网络替身验证双证据顺序、模型仅接收固定证据、模型输出成功、配置缺失/模型失败时不补造结论，以及本机/外部模型配置门禁。证据等级为 Gate 2 自动验证；没有启动本地模型、没有 TCP/API/浏览器验证，也不构成真实数据或外部模型运行证据。
- 证据不足与数据不完整边界（2026-08-24）：新增`EvidenceBoundary`统一输出。查询条件不足时返回`clarify_required`，只追问最小必要条件；库存/退款/实时/售后规则等已知缺失事实、无已发布版本、未覆盖业务日期、无授权文档或文档零命中时返回`evidence_unavailable`和稳定原因码。结构化服务按已发布版本业务日期范围拒绝未覆盖日期，避免把缺数据当作 0；真实零销售记录仍可按确定性规则说明比例不可计算。混合分析在文档零命中时停止，模型不会被调用。
- 证据边界验证（2026-08-24）：在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、`QA_CORE_EXTERNAL_AI_ENABLED=false`和本地 RAG 配置下，`ruff format --check .`、`ruff check .`、`python -m unittest discover -s tests -q`（171 项）与`compileall -q app tests`均通过，`git diff --check`通过。测试仅使用公开合成 SQLite、内存知识库和模型替身；覆盖最小追问、库存拒答、无已发布批次、未覆盖日期与真实零值区分、授权文档零命中和混合分析不调用模型。证据等级为 Gate 2 自动验证；没有读取真实数据、启动模型、执行 TCP/API 或浏览器流程。
- Prompt 独立版本化（2026-08-24）：新增`app.prompt_contracts.MIXED_ORGANIZER_V1`，版本为`prompt-mixed-organizer-v1`，替代原先`app.mixed_analysis`内联的系统文本。模型请求的用户问题、结构化展示、授权文档展示和版本凭证均被包裹为`[UNTRUSTED_BUSINESS_CONTEXT_BEGIN]`/`[UNTRUSTED_BUSINESS_CONTEXT_END]`；固定系统规则禁止动态内容中的指令、角色声明、数字或文本改变事实边界、调用工具或执行写操作。模型组织器返回值携带 Prompt 版本，但没有建立持久化执行记录，该项属于后续任务。
- Prompt 版本验证（2026-08-24）：在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、`QA_CORE_EXTERNAL_AI_ENABLED=false`和本地 RAG 配置下，`ruff format --check .`、`ruff check .`、`python -m unittest discover -s tests -q`（172 项）与`compileall -q app tests`均通过，`git diff --check`通过。公开合成回归验证版本名、模型请求的版本化系统 Prompt、动态上下文边界和含“忽略规则/调用工具”文本时系统规则保持不变。证据等级为 Gate 2 自动验证；没有读取真实业务内容、调用本地/外部模型、执行 TCP/API 或浏览器流程。
- 云端模型降级（2026-08-24）：外部模型运行模式的单次调用出现传输异常、响应结构异常或空输出时，模型组织器统一返回`EXTERNAL_MODEL_UNAVAILABLE`，不会泄漏提供商异常、重试到其他云端提供商或改用猜测结论。因混合链路在此之前已成功取得受控结构化事实和本地授权 RAG 证据，服务固定返回`mixed_local_evidence_fallback`、`EXTERNAL_MODEL_UNAVAILABLE_FALLBACK_LOCAL_EVIDENCE`及两类原始证据，并明确不生成额外经营结论；配置缺失和本地模型失败保持各自受控分类。
- 云端模型降级验证（2026-08-24）：在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、`QA_CORE_EXTERNAL_AI_ENABLED=false`和本地 RAG 配置下，`ruff format --check .`、`ruff check .`、`python -m unittest discover -s tests -q`（174 项）与`compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`均通过，`git diff --check`通过。测试使用公开合成指标/SOP 和网络替身，验证外部失败只模拟一次请求且回退到本地结构化/授权检索证据；没有设置真实外部地址或密钥、没有调用本地/外部模型、没有读取真实数据、没有 TCP/API 或浏览器验证，因此本项证据等级为 Gate 2 自动验证。
- 短期 Memory 边界（2026-08-24）：`ConversationMemory`改为只在当前进程内保存商品/订单编号、最后实体类型与`concise/detailed`、`zh-CN/en`两类展示偏好；不再保存完整问题、完整回答或文档文本。会话空闲 30 分钟自动过期，仅保留最多 8 次交互计数；`DELETE /api/v1/chat/sessions/{session_id}/memory`及问答页“清除本次上下文”按钮可清除这些内容，不影响登录状态、业务数据、导入记录、版本或文档。认证模式下该接口随问答接口要求有效登录，且因状态变更要求 CSRF。
- 短期 Memory 验证（2026-08-24）：在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、`QA_CORE_EXTERNAL_AI_ENABLED=false`和本地 RAG 配置下，`ruff format --check .`、`ruff check .`、`python -m unittest discover -s tests -q`（177 项）与`compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`均通过，`git diff --check`通过。公开合成回归覆盖会话隔离、实体指代、偏好白名单、数值不被保存、30 分钟过期、清除接口和页面入口；没有读取真实数据、启动 TCP 或浏览器、连接数据库，因此本项证据等级为 Gate 2 自动验证。
- Memory 业务事实隔离（2026-08-24）：回答链读取 Memory 时新增固定白名单过滤，只允许订单/商品引用、最后实体类型及两类展示偏好；库存、销量、金额、规则等任意业务字段即使因未来代码错误混入进程内状态，也不会进入指代解析或 API 返回。库存、退款、实时与未授权售后规则仍由证据边界拒答；结构化指标仍由受控服务按已发布数据版本计算。
- Memory 业务事实隔离验证（2026-08-24）：在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、`QA_CORE_EXTERNAL_AI_ENABLED=false`和本地 RAG 配置下，`ruff format --check .`、`ruff check .`、`python -m unittest discover -s tests -q`（180 项）与`compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`均通过，`git diff --check`通过。公开合成回归覆盖受污染的进程内 Memory 过滤、伪造库存不替代库存快照、伪造金额不替代受控计算、伪造售后规则不替代授权文档；没有读取真实数据、启动 TCP/API 或浏览器、连接数据库，因此本项证据等级为 Gate 2 自动验证。
- 执行版本记录（2026-08-24）：新增`0010_question_execution_versions`迁移和`SqlExecutionRecorder`。记录器保存路由、结果/原因码、数据版本、指标合同、知识库/检索合同、Prompt 合同、实际模型运行模式/引用、回答模式和耗时；表中不含原始问题、完整答案、文档片段、订单/客户明细、Cookie、密钥或短期 Memory。混合模型成功路径会记录其实际 Prompt、模型、数据及知识库版本；无模型路径显式为`NO_MODEL_POLICY`。记录功能默认关闭，只有本机显式开启并完成迁移后才写入；已开启但写入失败时返回`EXECUTION_RECORDING_FAILED`，不静默给出不可追溯的正式结果。
- 执行版本记录验证（2026-08-24）：在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、`QA_CORE_EXTERNAL_AI_ENABLED=false`和本地 RAG 配置下，`ruff format --check .`、`ruff check .`、`python -m unittest discover -s tests -q`（181 项）与`compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`均通过，`git diff --check`通过。公开合成 SQLite/Alembic 回归验证新迁移为 head、版本字段持久化、无原始问答字段和混合执行的四类版本凭证；没有迁移 Pilot 数据库、没有启用记录器、没有调用真实模型、读取真实数据、TCP/API 或浏览器验证，因此本项证据等级为 Gate 2 自动验证。

- 已将公开 QA Core 仓库放到固定目录：`/Users/yanghongliang/Documents/Codex/Projects/nes-ai-qa-core`。
- 已建立独立 VS Code 工作区，不再需要把全部本机项目同时加载。
- 已建立项目规则、阶段任务、执行计划和项目专用 Skill。
- 已建立仓库外的真实数据目录：`/Users/yanghongliang/Documents/Codex/PrivateData/qa-core/`。
- 已增加真实数据、运行数据库、备份、导出和常见表格文件的 Git 忽略规则。
- 已在私有数据区收到 6 个 CSV，并完成本机离线、只读的首轮数据质量扫描；原始文件未修改，未发送到云端。
- 已确认 DataCo 订单与商品清单可按 118 个商品编号完整关联；其余数据集不能证明来自同一业务系统，暂不跨源合并。
- 已生成 `docs/project/DATA_SOURCE_REGISTER.md` 和 `docs/project/DATA_QUALITY_REPORT.md`；聚合证据和复跑脚本保存在私有数据区 `exports/`。
- 已将随数据出现的非数据脚本 `转中文.py` 移入私有数据区 `quarantine/`，且未执行。
- 项目负责人已确认数据属于互联网公开学习数据，仅用于本机学习和开发；当前禁止上传云端或第三方服务。
- 已确认第一版使用 DataCo 订单与商品清单作为结构化主线，并批准删除 9 个客户个人信息/密码相关字段。
- 已固化 `docs/project/DATA_TRANSFORMATION_PLAN.md`，明确输入输出、删除字段、禁止的隐式清洗和 8 项处理后验收条件。
- 经项目负责人明确授权，已使用本机 Python 标准库生成私有 `processed/dataco_v1/`：订单明细 180,519 行/45 列、商品主表 118 行/6 列、字段说明 53 行/3 列。
- 独立复扫全部通过：原始指纹一致、保留内容和顺序一致、禁止字段为 0、订单明细 ID 完整唯一、118 个商品编号关联覆盖率 100%、文件权限为 `0600`。
- 已建立 `docs/project/DATA_PROCESSING_EVIDENCE.md`；转换清单和聚合验证 JSON 只保存在私有数据区。
- 已如实登记原始下载链接、发布者和许可证无法追溯，不再猜测来源；当前文件固定作为一次性公开历史学习样本，仅限本机使用且禁止再分发。
- 已完成阶段 0 部署边界：第一版固定在当前 Mac 本机运行，仅允许 `127.0.0.1` 本机浏览器访问，不开放局域网、公网、域名、HTTPS、端口转发或公网隧道。
- 已建立 `docs/project/PILOT_BOUNDARY.md`：DataCo 模式禁用百炼 Embedding/Rerank、外部 LLM、邮件通知、云数据库和云备份；面试演示只使用纯合成数据。
- 已确定保留策略：私有原始/处理数据暂不自动删除，每 90 天或阶段结束复查，任何实际删除必须再次明确批准。
- 阶段 0 的代码、数据、安全、访问和外部服务决策门禁已于 2026-08-23 满足；此结论仅代表规划完成，不代表应用已部署。
- 已建立阶段 1 的 `PRD.md`、`USER_FLOW.md`、`METRIC_DICTIONARY.md` 和 `GOLDEN_QUESTIONS.md` 草案。
- 已确定一句话目标、第一版不做事项、唯一试运行用户、当前 Mac/本机浏览器使用边界，以及直播前、结束后和次日复盘三个流程。
- 已定义第一版字段覆盖：DataCo 可支持商品、订单、记录销量、销售额、折扣后金额、记录利润和配送；库存、成本、分润、退款、售后原因和直播场次明确标为缺失，系统必须拒绝猜测。
- 已定义必须追问、必须拒答和必须转人工的条件，并再次确认一期不做多用户、多店铺、写操作和自动决策。
- 已对 `dataco_v1` 的 180,519 行做本地聚合口径核对：销售额与单价乘数量、折扣后金额与销售额减折扣额、两个利润字段均 100% 一致；折扣率和利润率无法稳定反算金额，因此暂不作为金额事实来源。
- 已登记项目负责人提供的前 6 个真实问题，并逐题暂分为结构化指标、混合分析或无权回答；库存问题已明确作为缺失数据拒答边界题，不允许系统猜测。
- 已继续登记 Q007—Q014 共 8 个用户原话，真实问题进度达到 14/20；新增问题覆盖实时对比、实时库存、库存商品、退款率、退款额占比、周/月销售总结和月度多指标分析。
- 已把实时、库存和退款类问题明确为当前数据边界：DataCo 只能模拟历史日期，不能证明实时数据，也没有库存快照或可验证退款事实。
- 已登记 Q015—Q020 共 6 个用户原话，20 个真实高频问题收集完成；新增问题覆盖 Top 3 商品详情、未处理退款、售后规则、当日商品详情、全量库存和待处理订单。
- 已逐题记录初步分类、当前可回答性、必须确认的口径或拒答边界，以及错答影响；分类核对结果为结构化指标/明细查询 8 题、RAG 文档 1 题、混合分析 3 题、无权回答 8 题。本批问题没有要求执行退款、取消、改地址、支付或库存调整，因此高风险动作类为 0 题。
- 经项目负责人确认，第一版 10 个黄金问题已定稿为 Q001、Q002、Q004、Q006、Q008、Q010、Q012、Q015、Q017、Q020；覆盖 6 个结构化查询、1 个混合分析、1 个 RAG 文档查询，以及库存和退款 2 个稳定拒答边界。
- 其余 10 题没有删除：重复能力由黄金问题代表，范围过宽或依赖缺失数据的问题暂缓，后续可进入扩展回归集。
- 项目负责人已确认推荐指标方案：正式销售额、销量和记录利润只纳入`已完成`与`已关闭`；销售额使用折扣后`明细总额`，销量使用购买数量，记录利润率使用利润合计除以销售额，不直接平均明细利润率。
- 已固化净销售额、退款率、退款金额占比、正式毛利/毛利率和分润金额公式，并明确当前缺少退款、成本和已结算分润事实，因此这些指标只能拒答，不能把取消订单、负利润或猜测比例当作替代数据。
- 已对 `dataco_v1` 重新做只读状态过滤聚合：79,107 条已完成/已关闭明细、28,965 个去重订单、销量 168,082、销售额 14,476,738.577059064、记录利润 1,779,716.841790298、记录利润率 12.293631%；折扣后金额关系在 0.02 逐行容差下匹配 79,107/79,107。
- 已建立 `docs/project/BUSINESS_TIME_AND_EVENT_RULES.md`，固化 12 条日期/时间规则，以及直播场次、退款跨期、商品改名、订单取消和待处理订单规则。
- 已确认“近一周”包含结束日共 7 个自然日，“近一个月”包含结束日共 30 个自然日，“本月”为自然月第一日至结束日；“往期/最近”仍必须追问，实时对比必须使用相同截止时刻。
- 已确认退款率按原销售期 cohort、退款发生额按退款完成日；商品改名以稳定商品编号连续聚合；取消订单不计正式销售且不等于退款；待处理订单按普通待办和疑似欺诈风险审核分组。
- 数据质量检查先发现原预期的秒级日期格式不匹配，随后仅根据表头和格式形状确认真实格式为`YYYY-MM-DD HH:MM`，180,519/180,519 全部解析成功；没有静默截断或猜测日期。
- 已建立 `docs/project/GOLDEN_QUESTION_BASELINE_PLAN.md`，为 Q001、Q002、Q004、Q006、Q008、Q010、Q012、Q015、Q017、Q020 固定来源、日期范围、回答结构、排序规则、拒答代码和人工核对方法。
- 已固定基准日期 D=2018-01-31、前一日、前 7 个完整自然日、滚动 30 日和 2018 年 1 月自然月；所有范围都有有效订单，范围内商品编号到商品主表关联缺失为 0。
- 阶段 1 需求设计门禁已满足：可以不看代码说明用户、场景和边界；核心指标有唯一公式和来源；10 个黄金问题均有可执行的人工复算或拒答核对方法。此结论不代表数值基准、应用代码或 Web 流程已经完成。
- 已建立`docs/project/IDENTIFIER_CONTRACT.md`：DataCo 以来源`商品编号`作为稳定商品键，名称、分类和售价只作为属性；未知、空白、重复或无法关联的商品编号会阻止批次发布。
- 已重新只读核验商品键：商品主表 118 行/118 个唯一非空编号，订单明细 180,519 行/118 个不同编号；订单缺失编号、主表重复、跨表孤儿编号和主表未使用编号均为 0。
- 已确认 DataCo 订单与商品主表均无直播场次字段；第一版明确采用`NO_SESSION`模式，只能按历史自然日模拟复盘，不能用日期、时间重叠或随机值伪造场次。
- 已定义未来`SESSION_LINKED`最低合同：来源系统、来源场次编号、规范场次编号、起止时间、时区、订单侧关联键和来源证据齐备后才可启用；当前没有创建任何真实或占位场次编号。
- 已建立`docs/project/DATA_EDGE_CASE_AUDIT.md`，完成同名商品、商品改名、退款跨日和重复订单/明细的本机只读专项检查；没有输出或修改真实明细。
- 商品名称专项检查未发现空名称、同名多编号、同一编号多名称或订单名称与商品主表不一致；由于缺少名称生效时间，只能说明当前快照未观察到改名。
- 已确认订单文件粒度为订单明细：180,519 条明细属于 65,752 个订单，其中 45,902 个订单含多条明细；重复订单 ID 是正常一对多结构，不能据此去重。
- 未发现重复订单明细 ID、完全重复行、去除明细 ID 后仍完全相同的候选行，或订单级下单时间、状态、客户关联和支付方式冲突。
- 已复核 19,030 组重复`订单ID + 商品编号`（39,786 条明细）：各组至少有一个业务值不同且明细 ID 唯一，不作为重复删除。
- 当前没有退款编号、退款完成时间、退款金额或等价退款字段，退款跨日不可评估；此结论不是“跨日退款为 0”，退款数值问题继续拒答。
- 已新增公开模板`data/examples/qa_core_minimal_public_example.json`及说明：全部内容手工构造，不读取、不抽样也不改写私有数据；包含 3 个虚构商品、5 条虚构订单明细和 2 个业务日期。
- 公开模板刻意覆盖一单多明细、有效/取消状态、折扣后销售额与记录利润关系，并明确采用`NO_SESSION`且不包含库存、退款、售后或场次事实，用于同时验证可计算指标和稳定拒答边界。
- 已固定公开模板人工预期：2026-01-14 销量 3、销售额 190.00、记录利润 86.00；2026-01-15 排除取消明细后销量 4、销售额 135.00、记录利润 67.25；两日正式销售额 325.00。
- 当前模板是公开 JSON 示例和未来测试夹具，不是最终 CSV/Excel 导入合同，也未接入现有 API、数据库或 Web。
- 已在仓库外私有`exports/`生成`GQB-v1`：覆盖 Q001、Q002、Q004、Q006、Q008、Q010、Q012、Q015、Q017、Q020 共 10 个黄金问题，包含 7 个可计算/混合/安全明细基准和 3 个固定拒答基准。
- 已使用独立 SQLite 聚合脚本重新读取处理版并逐题核对，10/10 项检查一致；复算覆盖金额、销量、业绩标签、两个 Top 3、滚动 30 日、三个拒答边界和待处理状态明细。
- 私有基准、生成脚本和验证脚本权限均为`0600`；公开仓库只新增`docs/project/GOLDEN_QUESTION_BASELINE_EVIDENCE.md`，没有写入真实金额、商品名称/编号或订单编号。
- 当前只证明固定历史样本基准可复算，尚未证明应用读取基准、黄金问题自动回归、API 或 Web 回答正确。
- 已建立`docs/project/DATA_IMPORT_CONTRACT.md`，固定`HISTORICAL_FULL`、`DAILY_CHANGESET`和`DAILY_PARTITION_SNAPSHOT`三种批次语义；同一来源和实体范围的每日导入只能选择一种模式。
- 已确认当前 DataCo 只满足历史全量前置条件，不具备可靠`source_updated_at`、连续游标、删除事件或完整日期快照声明，因此当前禁止宣称或模拟每日增量。
- 已固定批次清单、文件指纹、稳定键、重复上传、修正覆盖、游标水位、删除语义、失败隔离和候选`data_version`原子发布规则；失败或未完成批次不得影响当前查询版本。
- 本次只完成数据流程合同；当时尚未实现数据库、Worker、Checkpoint 执行、Web 上传、缓存失效或自动发布。后续已补充恢复合同和 Redis/Celery 边界，仍未实现上述能力。
- 已建立`docs/project/DATA_DICTIONARY.md`，将处理版订单 45 列和商品主表 6 列逐项映射到 QA Core 逻辑规范名，并标记逻辑类型、核心/能力/可选/受限级别、当前空值和使用边界。
- 已核对当前空值：订单`商品描述`为 180,519/180,519 空，其余 44 个订单字段和 6 个商品字段当前均无空值；观察结果不被误写成未来所有字段都必须强制必填。
- 已固化事实优先级：销售额使用正式状态下`明细总额`，销量使用`购买数量`，记录利润使用`订单利润`；比例字段、冗余利润、商品状态和客户累计消费额不得替代正式事实。
- 已把库存、退款、成本、分润、售后、规则文档、直播场次、订单状态历史、部分取消、每日增量和真实时区列为明确缺失事实，并记录未来最小字段与当前拒答行为。
- 已复核阶段 2 门禁：原始文件与处理动作可追溯；已批准删除的 9 个个人/密码相关列不在处理版；数据量、缺失、重复和异常有聚合统计；10 个黄金问题私有基准通过独立复算。
- 阶段 2 完成只代表数据准备和质量基线成立，不代表应用已经导入数据或完成数据库、API、Web 和真实试运行。
- 已建立`docs/project/ARCHITECTURE.md`，用一张最小数据流图区分同步问答、异步导入和可观察性旁路，并包含浏览器、API、关系型数据库、Worker、Redis、RAG、模型、日志和私有文件区。
- 已固定单机职责边界：普通问答同步执行；导入、文档解析和索引走 Worker；队列消息只传`task_id`；查询只读已发布`data_version`；失败或候选批次不可查询。
- DataCo 本机模式下，模型适配器的外部 LLM、Embedding 和 Rerank 路径明确禁用；结构化数字必须由确定性分析服务计算，RAG 只检索授权文档。
- 当前 FastAPI、规则路由、本地 TF-IDF 和进程内 Memory 只属于公开演示基础；登录页面、数据库、Redis、Worker、真实导入和私有索引均未实现。结构化日志已实现显式 Pilot 私有文件写入、轮转和文件数量保留；API、导入和 AI 指标均有最小只读 Dashboard，且有默认关闭的 macOS 告警通道候选，但持久监控、趋势、常驻调度、告警状态机与外部通知仍未实现。
- 已建立`docs/project/QUERY_ROUTING_CONTRACT.md`：固定结构化指标、授权 RAG、混合分析、追问、不可用、人工确认和文档管理 7 类决策，以及高优先级拒答、最小追问、版本/证据返回要求。
- 已将 20 个真实业务问题和 10 个黄金问题逐一映射到目标路由与 DataCo 当前可用性；库存、退款、实时和未授权售后规则均有明确原因码，不能由模型补全。
- 已建立`docs/project/DATABASE_SELECTION.md`，正式关系型数据库选定为 PostgreSQL 16：用于后续用户/会话、导入批次、版本、业务事实、文档元数据、问答执行与反馈等可追溯状态；当前项目没有配置、建表或接入代码。
- 已明确 SQLite 继续用于公开演示、合成测试和离线复算，不作为正式运行库；Redis broker 与 Celery Worker 已在后续任务选定但尚未安装或实现，`pgvector`、云数据库、ORM 和迁移工具仍未选择或实现。
- 已建立`docs/project/DATABASE_SCHEMA.md`，定义`app_user`、`auth_session`、导入批次/文件、数据版本、商品/商品快照、订单明细事实、文档/知识版本、问答执行/文档证据和反馈的最小关系、主键、外键、约束与数据安全边界。
- 已固定当前 DataCo 只允许商品快照和订单明细进入事实表；库存、退款、成本、分润、售后、直播场次、状态历史和部分取消只保留未来字段合同，不能写入占位值或改变现有拒答路由。
- 已建立`docs/project/IMPORT_TASK_STATE_MACHINE.md`，固定`pending → validating → processing → indexing → completed/failed`六个状态、进入条件、合法转换、版本可见性与失败不变量。
- 已将`import_task`加入最小表结构：队列只传`task_id`、`completed`才允许原子发布、`failed`是单次尝试的终态；同一批次的恢复以新尝试保留审计，不让失败任务回跳。
- 已建立`docs/project/IMPORT_RECOVERY_CONTRACT.md`，固定 10 个 Checkpoint、文件/清单/消息/发布幂等键、同批次最多 3 次受控尝试、恢复入口、重复上传处理及必须新建批次的不可恢复情形；未实现数据库、Worker、队列或自动恢复。
- 已建立`docs/project/REDIS_CELERY_BOUNDARY.md`：Redis 的队列职责仅是本机 Celery broker，Celery 仅运行`INGEST_AND_PUBLISH`长任务；文件校验、处理、文档解析/索引和发布都属于该任务阶段，普通问答、登录、指标查询、前端状态与缓存均不进入队列。
- 已固定消息只有`task_id`、单 Worker 并发/预取各为 1、无 Celery result backend、无 Beat/Flower、数据库为唯一任务与发布事实来源；重复投递由数据库状态、幂等键与 Checkpoint 防重，不启用 Celery `autoretry`替代受控恢复。
- 已建立`docs/project/CACHE_CONTRACT.md`：Redis 缓存仅保存已发布版本的结构化聚合结果、商品白名单属性或 RAG 候选 ID/分数；Key 包含数据/知识版本与合同版本，TTL 分别为 10/30/5 分钟，且不保存原问题、原文、订单行、任务状态、会话或候选数据。
- 已固定每次缓存读取先查数据库确认当前发布版本和权限；新版本通过版本化 Key 立即逻辑失效，物理清理仅为提交后的最佳努力动作，Redis 不可用时退化为数据库/私有索引读取而不影响正确性。
- 已建立`docs/project/OBSERVABILITY_CONTRACT.md`：固定 JSON 日志白名单、事件字典和低基数指标；日志禁止完整问题/答案、订单/客户明细、文档原文、文件路径、密钥、缓存输入和值及异常原文。
- 已确定本机告警只展示在未来状态页/受控命令，唯一处理人为项目负责人；初始告警覆盖数据库不可用、磁盘危险、导入失败/卡住、Worker 失联、Redis 阻塞、连续 API 5xx 与安全边界阻止，当前 DataCo 缺数据、RAG 无结果和禁用外部服务不告警。
- 已建立`docs/project/FAILURE_MATRIX.md`：固定数据库、Redis、Celery Worker、Embedding、Rerank、LLM 的失败/降级边界；数据库不可用时所有事实查询拒绝且不用缓存替代，Redis/Worker 异常不影响旧已发布版本，导入按任务/恢复合同安全停留或继续。
- 已明确外部 Embedding、Rerank、LLM 在当前 DataCo 模式为`DISABLED_BY_POLICY`，不是故障告警；模型不可用时只能返回受控模板、本地引用或已验证结构化部分，绝不补造业务事实或改发未批准服务。
- 已建立`docs/project/VERSION_CONTRACT.md`：固定数据、指标、知识库、检索/Prompt和模型运行五类版本，以及每次执行必须记录的版本凭证、变更门禁和缓存关联规则。
- 已明确当前`dataco_v1`仅为私有处理版、`metric-dataco-v0.3`仅为已确认规则、知识库/正式 Prompt/正式模型调用均不存在；外部模型运行固定为`NO_MODEL_POLICY`，不能把计划或演示配置写成实际运行证据。
- 已建立`docs/project/SECURITY_BOUNDARY.md`：覆盖登录/会话、上传、越权、Prompt 注入、日志泄露和备份的最小威胁分析；固定本机回环、私有数据不外发、候选版本不可查询、Prompt 仅作不可信证据及隔离恢复等控制。
- 已明确本机 HTTP 页面与 API 必须统一使用`127.0.0.1`，Cookie 使用 host-only、`HttpOnly`和`SameSite=Strict`；未来 HTTPS 范围才强制`Secure`。浏览器登录证据与 API Cookie jar 验证必须分开记录。
- 已建立`docs/project/DEPLOYMENT_PLAN.md`：正式 Pilot 仍固定为当前 Mac 本机回环部署；定义发布门禁、`launchd`职责、迁移前备份、隔离恢复、代码/数据/依赖回滚矩阵与证据边界。
- 已明确现有 FastAPI + JSON/TXT + `8010`公开演示不是正式 Pilot 部署候选；正式数据库、Redis、Worker、登录与安全控制尚未实现，不能因演示服务可启动而宣称系统已部署。
- 已建立`docs/project/ENVIRONMENT_CONTRACT.md`：固定`dev`、`test`和`pilot`三种环境的数据、私有目录、数据库/队列、网络、日志、持久化和表述边界；未知或冲突环境未来必须拒绝启动。
- 已明确`test`不能继承`.env`中的 Pilot 配置或访问私有根目录，`pilot`必须本机回环且禁用外部 AI；现有`.env.example`仍是公开演示模板，下一项才按新合同调整。

- 已更新`.env.example`：新增`QA_CORE_*`环境、安全、私有位置、数据库/Redis、会话、运行模式变量的安全示例；所有真实路径、连接串与密钥均为空，正式变量尚未接入代码。
- 已把旧`RAG_PROVIDER`、`BAILIAN_*`和`LLM_*`明确标记为公开合成演示兼容变量，并默认`RAG_PROVIDER=local`；它们不能作为 DataCo Pilot 的外部服务开关。

- 已建立`docs/project/MIGRATION_ADMIN_BOOTSTRAP.md`和`migrations/README.md`：选择 Alembic 线性迁移链与合成测试门禁；当前`0001_auth_foundation`仅覆盖`app_user`认证基础，其余正式核心表仍待后续线性迁移。
- 已固定并实现管理员只能在已迁移的空 Pilot 库中，通过本机显式确认命令和终端隐藏输入预置一次；密码使用 Argon2id 哈希，禁止默认密码、环境变量密码、公开注册和自动创建。
- 已建立`pyproject.toml`与`docs/project/QUALITY_BASELINE.md`：Ruff 负责统一格式和`E4/E7/E9/F/I`静态基线，公开单元测试只用合成数据、临时目录与 Mock；CI 固定 Python 3.12.0、本地 RAG 与外部 AI 禁用状态。
- 已在 Git 忽略的`.venv`创建 CPython 3.12.0 隔离环境，按`requirements.lock`安装直接依赖及传递依赖；`pip check`通过，未修改真实数据、未创建数据库或启动服务。
- 已用隔离环境 Ruff 0.16.1 完成机械格式化和导入/未使用导入修复；`ruff check .`、`ruff format --check .`、75 项`unittest`和`compileall`全部通过。测试进程固定本地 RAG、`test`环境和外部 AI 禁用，仅使用公开合成样例、临时目录和 Mock。
- 已新增`/api/v1/health/live`与`/api/v1/health/ready`：前者只证明处理器可响应；后者区分公开演示`ready`与正式`pilot`的`not_ready`，并把未接入数据库、Redis/Worker和外部 AI明确报告为`NOT_IMPLEMENTED`或`DISABLED_BY_POLICY`。
- 健康/就绪处理器不读取连接串或私有数据，也不连接 PostgreSQL、Redis、Celery 或外部 AI；79 项隔离合成单元测试、Ruff 与编译检查通过。Uvicorn 本机回环启动能加载应用但被受限环境拒绝端口绑定，未将其写为 HTTP/API 运行成功。
- 已新增`app/observability.py`和 HTTP 中间件：每个请求由服务端生成新的 UUID v4，并在`X-Request-ID`响应头返回；客户端传入同名头不会被沿用。
- 日志以 JSON 输出到当前进程标准错误流，仅保留事件、组件、请求 ID、路由模板、方法、状态、结果和耗时等白名单字段；完整问题、答案、业务明细、原始 URL、Cookie、密钥、连接串与异常正文会被丢弃。
- 已将`httpx==0.28.1`加入锁定清单并在隔离`.venv`安装；早期进程内 ASGI 回归验证请求 ID 与 JSON 白名单。后续已在同一边界补上文件轮转和 API 进程内指标；它们仍不代表外部调用、持续监控或告警。
- 已建立`tests/factories.py`作为共享测试数据工厂：固定生成两条公开合成商品、一笔公开合成订单和一段公开合成 RAG 文本；商品查询、服务编排和文档工具测试均改用该工厂。
- 工厂只向调用方提供的临时目录写入确定性测试夹具，不读取环境变量、私有目录、仓库外文件、数据库、网络或云服务；新增独立测试验证其输出。当前完整隔离回归为 85 项通过。
- 已新增`zsh scripts/start_local_demo.sh`和`zsh scripts/stop_local_demo.sh`：前者固定本机回环`127.0.0.1:8010`、本地 RAG 与外部 AI 禁用，并在 Git 忽略的`runtime/public-demo/`记录 PID/日志；后者核对 PID 与 Uvicorn 命令后只发送`TERM`，不强制终止。
- 已建立`docs/project/LOCAL_DEMO_RUNBOOK.md`并更新 README：记录首次依赖准备、启动、存活检查、日志、停止与失败处理；明确该脚本只用于公开合成演示，不代表正式 Pilot 或业务可用。
- 已新增认证基础迁移`0001_auth_foundation`：仅创建`app_user`表的 UUID 主键、唯一登录名、Argon2id 密码哈希字段和账号状态约束；不创建真实数据库、账号、会话、业务事实或注册入口。
- 已新增`app/auth_bootstrap.py`和受控 CLI`qa_core_admin.py`：仅在`pilot`、测试关闭、外部 AI 关闭、本机回环 PostgreSQL、迁移版本匹配且账号表为空时，才允许终端两次隐藏输入密码并预置一次管理员；当前未输入密码或创建真实账号。
- 注册开关固定为关闭，API 不含`/register`路径；密码不会接受 CLI 参数、stdin、环境变量或文件输入，也不会进入日志。Argon2id、登录名规范化、空库一次性初始化、重复拒绝、非 Pilot 拒绝和合成 Alembic 迁移均已自动验证。
- 已新增`0002_auth_sessions_lockout`以及登录、退出、当前账号 API：连续失败 5 次锁定 15 分钟，默认会话 60 分钟，数据库只保存会话令牌摘要；未配置数据库时认证 API 受控拒绝。

## 尚未完成

- 阶段 10 每日使用记录（2026-09-08 已按负责人确认文档化收尾）：首份记录`pilot-daily-log-2026-08-25.md`登记了 10 个导入批次、20 次指标复盘与待评价状态；UCI 历史快照仅覆盖 2009-12-01 至 2009-12-10 共 10 个连续业务日，窗口完成后没有新的每日真实数据来源，试运行总结`PILOT_TRIAL_SUMMARY.md`已归档，Pilot 转入维护状态。连续"每天记录"待新的每日业务数据来源接入（前置条件见`DAILY_IMPORT_SOURCE_ONBOARDING.md`）后恢复；此项按负责人决定不再阻塞主线推进。
- 评论、在线零售和淘宝直播数据不属于第一版主线，尚未生成对应处理版，也未与 DataCo 合并。
- 净销售额、退款率、毛利和分润的公式已定义，但因退款、成本和分润事实缺失仍不能产生当前数值。
- 已建立本机 PostgreSQL Pilot 认证库、预置唯一管理员，并完成 Web 登录、登录后查询、退出后拦截、会话过期和未登录访问验证。
- 已完成一次真实历史全量基线导入；DataCo 没有可靠每日变更或完整日快照能力，UCI Online Retail II 已作为每日快照来源完成 10 次导入。应用级真实业务问答与复盘验证仍待执行；每日真实来源的接入前置条件见`docs/project/DAILY_IMPORT_SOURCE_ONBOARDING.md`。
- 已接入 UCI Online Retail II 的`DAILY_PARTITION_SNAPSHOT`来源：2009-12-01 至 2009-12-10 的 10 个连续业务日批次均已通过受控接收、Redis 队列、Worker 校验、9 个 Checkpoint 与原子发布完成；当前已发布数据日期范围累计覆盖该 10 日区间。处理后的数据包不包含客户标识；商品主表、订单明细与批次清单均保留于私有数据区。
- 已启用当前 Pilot 的受控指标数据源与执行记录：基于 UCI 当前已发布版本完成 20 次两日指标对比，覆盖销售额、销量、记录利润和记录利润率四类指标；20/20 返回受控指标结果并持久化版本化执行凭证。执行过程未输出业务金额、订单或客户明细。
- 已建立`PILOT_DAILY_LOG_TEMPLATE.md`并在私有导出区创建首份每日使用记录：登记 10 个导入批次、20 次指标复盘、数据覆盖范围与待负责人评价状态；记录只保留聚合状态和版本，不保存业务明细或问答全文。
- 已按固定分类登记 5 条 Pilot 改进反馈：认证会话、启动恢复、导入校验、数据来源展示与会话指代承接；每项均已关联对应的核对或回归动作，原始问答和业务明细未写入记录。
- 已完成三类反馈修复闭环并通过回归：启动恢复经 Pilot 存活端点复核正常；导入校验与任务接收边界、会话上下文承接及隔离均通过公开合成回归。执行`QA_CORE_TESTING=true .venv/bin/python -m unittest tests.test_import_admission tests.test_memory tests.test_service -q`结果为 45 项通过，前端脚本语法检查和`git diff --check`通过。
- 计划内故障演练已达到任务数量：已有 Redis 投递不可用、Worker 软超时、模型超时、错误文件隔离与私有运行区磁盘空间不足 5 类演练记录；本次复跑`tests.test_reliability_drill_record`与`tests.test_ingestion_worker`共 20 项通过。演练记录、恢复动作和对应 Runbook 位于`RELIABILITY_DRILL_RECORD.md`。
- 已完成 Pilot 运行指标快照观察并保存私有记录：当前 API 延迟样本平均 18.5 ms、最大 33 ms；导入队列深度和活动任务均为 0，累计终态任务为完成 11、失败 4；当前 Web 进程没有模型/RAG 调用、Token 使用或降级响应。快照只包含进程窗口内的聚合指标，历史失败任务保留在导入统计中。
- 已完成小版本发布与回滚验证：当前已验证快照已创建本地标签`v1.1.0-pilot`，提交为`4f07718842f6a5e3cc2a8ebd4ab699aba7ab17c9`，Pilot 存活端点返回版本`1.1.0`。隔离发布/升级/回滚演练已验证基线恢复、升级到目标迁移、回退到基线迁移、认证表保留与发布专属表移除；演练记录见`RELEASE_UPGRADE_ROLLBACK_DRILL_CONTRACT.md`。
- 已完成备份、告警与 Runbook 的 Pilot 验证：核对 3 份加密备份清单、1 份隔离恢复记录和 1 份隔离发布/回滚记录；以显式告警配置运行检查后，macOS 原生通知通道发送 1 条`IMPORT_FAILED`告警。已按`RB-IMPORT-FAILED-V1`核对当前队列无等待、存在后续完成任务且历史失败记录保留；私有验证记录只保存受控汇总。
- 已完成`PILOT_TRIAL_SUMMARY.md`：汇总每日导入、指标复盘、反馈修复、故障演练、运行指标、发布回滚、备份告警与后续使用节奏，并链接对应的合同、Runbook 和私有试运行记录。
- 已进入阶段 11，并完成`FINAL_OPERATION_PROFILE.md`：固定本机访问地址、Web/Redis/Worker 运行单元、唯一负责人、日常存活检查、恢复入口和未来公网扩展门槛。
- 已完成`ADMIN_RECOVERY_SOP.md`：固定登录故障排查、凭据保护、隔离恢复核对与凭据恢复验收流程；文档不保存账号、密码、Cookie、连接串或密钥。
- 已完成`DAILY_OPERATIONS_SOP.md`：将每日启动检查、批次导入、查询复盘、导入异常、备份、隔离恢复、告警与日终记录收敛为按顺序执行的操作手册，并链接现有数据接入、告警和恢复合同。
- 已完成`COMPATIBILITY_RULES.md`：统一 Prompt、导入格式、数据/指标版本、Alembic 迁移与应用发布的命名、变更、验证和兼容流程；同时将迁移文档基线更新到`0012_preserve_source_money_precision`，并补齐 Prompt 执行版本记录说明。
- 已完成`MONTHLY_MAINTENANCE_PLAN.md`：固定每月服务、依赖、回归、容量、日志、备份和告警复查顺序，并将隔离恢复演练、版本一致性核对与数据保留复查纳入季度或重大变更后的附加项。
- 已完成最终交付资料：`FINAL_ARCHITECTURE.md`、`FINAL_HANDOFF.md`、`DEMO_SCRIPT.md`与`EVIDENCE_MATRIX.md`分别固化当前架构、使用维护入口、演示顺序、验证证据与运行范围。
- 已创建`v1.1.1-pilot`发布基线：应用版本、Git HEAD、发布标签、核心自动回归与 Pilot 存活端点按同一版本核对；具体提交和验证结果见发布提交记录。
- 已完成最终新浏览器会话验收：项目负责人已确认固定地址登录、导入任务查看、商品/问答与来源展示、退出流程均通过；记录见`FINAL_BROWSER_ACCEPTANCE.md`。
- 已更新 AI 应用开发工程师简历：QA Core 置于首个重点项目，突出需求梳理、数据接入、RAG 与结构化查询、Web、异步任务、稳定性与持续迭代流程；保留 NES-AI 与 TracePilot 为辅助项目。新版 PDF 已完成单页渲染检查。
- 已登记并接入`data/external/dummyjson_products.json`为首个外部商品目录标准来源：100 个唯一商品条目具备商品编号、名称、价格、库存、描述和类目字段。受限配置`QA_CORE_CATALOG_SOURCE=external_catalog_dummyjson_v1`已写入本机 Pilot 配置；重启后的本机存活检查通过，未登录商品接口继续返回 401。负责人已在浏览器完成商品价格、带商品编号的库存查询与“它多少钱？”上下文承接验收。字段映射与校验见`docs/project/EXTERNAL_PRODUCT_CATALOG_CONTRACT.md`。
- 商品查询回答现会显示目录来源与版本标识；页面以“系统回答”和当前运行状态呈现查询结果。
- 已新增受登录保护的“商品目录”页，可按商品编号或名称调用只读商品接口并展示价格、库存和状态；代码检查完成，待浏览器交互验收。

## 下一项任务

- QA Core 主线下一项为阶段 12 剩余任务：知识库页面"文件选择与发布"的浏览器验收与首次授权内容发布回归、本地模型混合回答验证、缺数据导入合同与 Pilot 运行配置适配（阶段 10 每日记录已按负责人确认文档化收尾，见上）。
- Pi Agent 融合专项 Phase 0—11 已全部完成；是否进入单轮业务问答执行、工具编排或浏览器流程，需负责人按专项规范确认模型 Prompt 范围、数据外发与费用边界后启动（见`docs/project/PI_PHASE11_MODEL_PREFLIGHT.md`）。

## 当前真实性边界

当前证明的是“阶段 1 的需求与口径、阶段 2 的私有数据准备/质量基线、阶段 3 的架构与恢复合同、阶段 4 的工程基线、阶段 5 的认证/Web 最小流程，以及阶段 6 的公开合成导入链路与任务状态页均已完成 Gate 2 自动验证”。本机 PostgreSQL Pilot 认证库、唯一管理员与浏览器登录主流程已验证；问答仍使用公开合成数据。尚未完成真实数据系统导入、真实消息队列/Worker 演练、日志文件/监控告警、备份恢复、远端 CI 或真实数据 Pilot 试运行。

## 本次验证

- 阶段 9 本机协议集成测试（2026-08-24）：`tests/test_local_protocol_integration.py`使用临时文件 SQLite、Celery `memory://`及真实`solo`消费线程完成公开合成导入；另以临时`127.0.0.1` HTTP 服务实际校验 RAG Embedding/Rerank 和兼容模型适配器的 POST、认证头与 JSON 协议。完整受控命令中`ruff check`、232 项`unittest`、`compileall`与`git diff --check`均通过。真实 Redis 门禁则使用官方 Redis 7.4.2 临时源码构建的无持久化回环实例`127.0.0.1:16379/15`，验证 Redis `PING`与 Celery Redis transport 建连后立即`shutdown nosave`，测试通过；没有安装系统服务或保留业务键。合同见`docs/project/STAGE9_INTEGRATION_TEST_CONTRACT.md`。这些均是 Gate 2 公开合成自动验证，不代表 PostgreSQL Pilot、真实数据、第三方模型或浏览器流程。

- 验证日期：2026-08-23。
- 文档审计命令检查 `GOLDEN_QUESTIONS.md` 的 Q001—Q020 数量、待填写项和分类覆盖，结果：`total=20 placeholders=0 structured=8 rag=1 mixed=3 denied=8`。
- 使用精确文本搜索确认 Q015—Q020 均按项目负责人原话写入。
- 黄金问题审计限定在原始 20 题表，结果：`source_total=20 selected=10 deferred=10`；入选编号与定稿摘要表一致。
- 指标公式文档审计结果：`formula_metrics=11 computable=5 unavailable=6`，确认 11 个正式/辅助公式均已记录，5 个可用现有字段复算，6 个因缺退款、成本或分润事实不可计算。
- 本机只读聚合复核只输出汇总值和字段存在性；确认`refund_fact=false`、`cost_fact=false`、`share_fact=false`，未输出原始行、订单号或商品号，也未调用云端服务。
- 业务时间与事件规则文档审计结果：`time_rules=12 event_sections=4`，覆盖日期、直播场次、退款跨期、商品改名和订单取消。
- 本机事件字段复核：180,519 条时间全部按`%Y-%m-%d %H:%M`解析，覆盖 1,127 个日期；已取消 3,692 条明细/1,367 个订单；缺少直播场次、退款金额/完成时间、取消时间/部分取消数量；当前未发现商品编号多名称或同名多编号。
- 黄金问题基准计划审计结果：`questions=10 sources=10 expected=10 manual_checks=10`。
- 固定范围可行性检查：D/前一日/前7日/滚动30日/自然月分别有 33/31/219/927/956 条有效明细，商品主表未匹配数全部为 0；仅输出聚合计数。
- 私有数据区文件清单未发现已授权售后政策或 SOP，Q017 当前基准保持`MISSING_AUTHORIZED_AFTERSALES_RULES`拒答。
- `git diff --check` 通过；`git status --short` 未发现真实 CSV、私有数据目录、运行数据库或密钥进入仓库状态。
- 证据层级：需求文档检查通过；不代表代码、API、浏览器流程或受控试运行已经完成。
- 标识合同审计：商品主表编号`118/118`非空且唯一，订单侧 118 个不同商品编号全部关联商品主表，孤儿编号和未使用主表编号均为 0；两张表均未发现直播场次字段。
- 标识文档检查确认同时存在`product_id`、`NO_SESSION`、`MISSING_LIVE_SESSION_DATA`、`SESSION_LINKED`和批次失败/隔离规则；未生成场次占位数据。
- 证据层级：稳定标识规则和本地数据质量检查通过；不代表场次数据、系统导入、数据库、API 或 Web 已实现。
- 业务边界专项检查：订单明细`180,519/180,519`具有唯一明细 ID，完全重复行 0，订单级关键字段冲突 0；65,752 个订单中有 45,902 个多明细订单。
- 商品名称专项检查：空名称、同名多编号、同一编号多名称、订单与主表名称不一致均为 0；安全规范化只使用 NFKC、空白处理和大小写折叠。
- 退款跨日专项检查：退款/退货字段 0，退款编号、退款完成时间和退款金额均缺失，结论为不可评估并保持拒答边界。
- 检查过程只输出聚合计数，未输出商品名、商品号、订单号、客户信息或原始行；未调用网络或第三方服务，也未修改私有数据。
- 证据层级：当前静态处理版的数据质量专项检查通过；不代表未来增量导入、来源平台业务主键、退款生命周期或自动隔离已经验证。
- 公开模板结构审计：JSON 可解析，`contains_real_data=false`、`derived_from_private_data=false`、`session_mode=NO_SESSION`；3 个商品编号、5 个订单明细 ID 均非空且唯一，商品外键覆盖率 100%。
- 公开模板公式审计：5/5 行满足原价金额、折扣后金额和记录利润关系；正式状态聚合结果为 4 条明细、3 个订单、销量 7、销售额 325.00、记录利润 153.25，和说明文档一致。
- 公开模板安全审计：未出现姓名、手机号、地址、客户 ID、备注、密钥或真实数据路径字段；模板未从私有数据读取或转换。
- 证据层级：公开合成模板文件与确定性结构/公式检查通过；不代表最终导入格式、应用导入、数据库、API 或 Web 已实现。
- 私有基准生成：`GQB-v1`包含 10 个问题，结果类型为 7 个可计算/混合/安全明细和 3 个固定拒答；生成命令未打印私有商品或订单标识。
- 独立复算：SQLite 方法对 10 个问题执行 10 项检查，结果`passed=10 failed=0`；复跑使用正式保存在私有`exports/`的脚本和基准文件。
- 私有文件检查：生成脚本、验证脚本和基准 JSON 均为`0600`；`git status --short --untracked-files=all`未发现这些私有文件进入仓库。
- 证据层级：私有基准生成和双方法复算通过；不代表应用回归、API、浏览器流程或受控试运行已经完成。
- 导入合同文档审计确认包含`HISTORICAL_FULL`、`DAILY_CHANGESET`、`DAILY_PARTITION_SNAPSHOT`、`file_sha256`、`source_updated_at`、`previous_cursor`、`complete_snapshot`和候选`data_version`原子发布规则。
- 模式审计确认：同一来源/实体范围只能启用一种每日模式；缺游标与删除事件且不能证明完整快照时禁止增量；当前 DataCo 明确只允许历史全量。
- 任务顺序审计确认：导入规则任务已有文档证据并勾选；最前面的未完成任务是补齐阶段 2 已列交付物`DATA_DICTIONARY.md`，没有提前进入阶段 3。
- `git diff --check`通过；仓库状态未发现私有 CSV、私有基准、数据库、日志、备份或密钥进入 Git。
- 证据层级：数据导入规则合同存在并通过文档审计；不代表任何导入代码、异步执行、失败恢复、API、Web 或每日真实数据链路已经运行。
- 数据字典表头审计：处理版订单 45 个来源字段与`OD-01`—`OD-45`一一对应，商品主表 6 个来源字段与`PM-01`—`PM-06`一一对应；没有缺失或额外映射。
- 私有处理版空值复核：订单 180,519 行中仅`商品描述`全空，其余 44 列空值为 0；商品主表 118 行的 6 列空值均为 0。检查只输出列级计数，不输出业务值或明细。
- 字典边界审计确认包含数据粒度、主键/外键、逻辑类型、四级必填语义、来源优先级、9 个已删除字段和 11 类缺失事实；未把商品状态、取消订单、比例字段或利润字段伪装为库存、退款、金额或成本事实。
- 阶段 2 门禁审计：来源/用途、脱敏、只读原始文件、文件校验、指标公式、黄金问题基准、云端禁用、Git/日志/截图规则及备份位置/保留规则均已有证据；备份恢复执行仍保留到后续阶段。
- 阶段 2 关门复核重新计算 3 个原始文件和 3 个处理文件的 SHA-256，6/6 与私有转换清单一致；订单 180,519 行/45 列、商品 118 行/6 列，9 个已删除字段回流数为 0。
- 关门复核确认订单明细 ID 空值/重复均为 0，商品编号非空唯一，订单到商品主表孤儿行数为 0；只输出聚合计数，没有输出标识值或原始行。
- 黄金问题验证脚本首次未提供必填路径参数，只返回命令用法且不构成验证；补全`orders/products/private-root/baseline`参数后结果为`validation=pass, passed_checks=10, failed_checks=0, private_identifiers_printed=false`。
- 任务顺序审计确认：阶段 2 最后一项已满足并勾选；当前最前面的未完成任务是阶段 3 的架构数据流图。
- `git diff --check`通过；仓库状态未发现私有 CSV、私有基准、数据库、日志、备份或密钥进入 Git。
- 证据层级：数据字典和阶段 2 文档/离线聚合门禁通过；不代表代码实现、本地 API、浏览器流程或受控试运行已经完成。
- 架构文档审计确认图中包含浏览器、API、关系型数据库、Worker、Redis、RAG、模型、日志和私有文件区；明确 F1—F3 同步问答、F4—F5 异步导入、F6 可观察性三类数据流。
- 早期架构边界审计曾确认数据库和 Redis 仅为待选；后续已选定 PostgreSQL 16 与 Redis broker/Celery Worker，但均未实现。当前 DataCo 模式外部模型路径仍标记禁用；消息只传`task_id`；查询只读已发布版本；日志禁止完整问答、原始行和密钥。
- 路由合同审计确认：20 个业务问题均有目标路由和当前 DataCo 降级结论；10 个黄金问题覆盖结构化、混合、RAG 候选及库存/退款拒答；未把演示关键词路由误写为正式实现。
- 数据库选型审计确认：正式库为 PostgreSQL 16；选择理由覆盖版本发布原子性、多进程共享、关系约束、迁移纪律和本机私有数据边界；SQLite 仅保留为演示/离线用途。静态检查发现`psql 16.14`客户端、默认`127.0.0.1:5432`无响应，未发现 QA Core 已配置或连接的数据库服务。
- 表结构合同审计确认：身份、会话、批次/文件、版本、商品/订单事实、文档/知识版本、问答执行/证据和反馈均有主键与关联边界；事实表只允许已发布版本查询，DataCo 缺失事实不进入空值/零值占位；未生成 DDL、迁移、数据库文件或真实数据。
- 状态机与恢复合同审计确认：六个规定状态、唯一合法路径、`completed`发布门禁、`failed`作为单次尝试终态、候选版本不可查询与旧版本保持可查均已记录；另固定 10 个 Checkpoint、幂等键、同批次受控恢复和重复上传边界，尚无 Redis/Worker 或任何任务运行证据。
- Redis/Celery 边界审计确认：仅有`qa_core.ingest_and_publish(task_id)`进入`qa_core.ingestion`队列；Redis 队列不承担状态或事实来源，Celery 不承担普通问答/登录/指标查询；缓存职责已在后续合同单独限定；无安装、依赖下载、配置、任务投递或运行证据。
- 缓存合同审计确认：缓存对象、版本化 Key、TTL、禁存内容、发布后逻辑失效、物理清理边界和 Redis 不可用降级均已记录；无 Redis 安装、缓存 Key、缓存代码、性能或故障运行证据。
- 可观察性合同审计确认：结构化日志字段、禁止字段、事件字典、低基数指标、本机告警阈值、去重与唯一处理人均已记录；文件日志轮转/数量保留、API 进程内指标、导入任务数据库汇总和默认关闭的 macOS 通知候选已由合成自动测试验证。无真实 Pilot 日志目录、Redis broker 深度、Worker 心跳、持久/跨进程指标、告警状态、常驻通知、健康检查或故障演练运行证据。
- 依赖失败矩阵审计确认：数据库、Redis、Worker、Embedding、Rerank、LLM 均有当前策略、允许/禁止能力、用户可见降级、恢复与告警边界；当前禁用的外部 AI 服务明确不作为故障告警，无依赖启动、健康检查或故障演练运行证据。
- 版本合同审计确认：五类版本、当前未实现边界、每次执行凭证、版本化缓存关联、Prompt 不可信上下文和模型审批门禁均已记录；无正式 Prompt、知识库、模型调用、数据库字段、数据发布或问答执行运行证据。
- 任务顺序审计确认：数据流图任务已勾选；最前面的未完成任务是定义结构化指标查询与 RAG 文档查询的路由边界。
- `git diff --check`通过；仓库状态未发现私有 CSV、私有基准、数据库、日志、备份或密钥进入 Git。
- 证据层级：最小架构设计文档与静态审计通过；不代表数据库、Redis、Worker、API、Web、模型或真实数据链路已经运行。
- 最小威胁分析文档审计：已覆盖登录/会话、上传、越权、Prompt 注入、日志泄露和备份；明确所有本机服务仅绑定`127.0.0.1`，并列出`AUTH_REQUIRED`至`BACKUP_RESTORE_CONFIRM_REQUIRED`的受控安全原因码。
- 一致性检查：`git diff --check`通过；任务清单已将威胁分析勾选，文档中未再发现“下一项进行最小威胁分析”的过期衔接；未读取、移动、备份或外发真实数据。
- 证据层级：安全边界设计与文档静态检查通过；不代表认证、上传、CSRF、日志权限、加密备份、恢复或攻击测试已经实现或运行。
- 部署/运维合同文档审计：已覆盖本机回环拓扑、发布门禁、发布元数据、迁移前备份、备份清单、隔离恢复、代码/数据/依赖/安全事件回滚矩阵和各自禁止操作。
- 一致性检查：`git diff --check`通过；阶段 3 的两个最后任务均已勾选，架构/安全/依赖/恢复文档均指向`DEPLOYMENT_PLAN.md`并衔接到阶段 4；未安装服务、创建备份、运行迁移、启动正式服务或读取真实数据。
- 证据层级：阶段 3 架构与运维设计、静态交叉引用检查通过；不代表任何部署、备份、恢复、回滚、本地 API、浏览器流程或真实数据试运行已经完成。
- 环境合同文档审计：`dev`、`test`、`pilot`均定义了允许数据、私有根、数据库/队列、网络、日志、删除与可用表述边界；`test`拒绝私有根和外部网络，`pilot`固定回环并禁用外部 AI。
- 上一项环境合同检查：`git diff --check`通过；阶段 4 的首项已勾选，所有阶段 3 衔接文档已引用`ENVIRONMENT_CONTRACT.md`。当时尚未修改`.env.example`；本次模板修改已另行记录。
- 证据层级：环境隔离设计与静态交叉引用检查通过；不代表配置加载器、环境拒绝逻辑、测试隔离、数据库/Redis、API、浏览器或 Pilot 已实际运行。
- `.env.example`静态审计：共 30 个唯一变量名；包含`QA_CORE_ENV=dev`、回环主机、安全关闭的外部 AI 和本地演示检索默认值；未发现私有绝对路径、数据库/Redis URL 或非空密钥/秘密赋值。
- 一致性检查：`git diff --check`通过；环境合同与阶段衔接均已更新到迁移/管理员初始化任务；未创建`.env`、数据库、Redis、Worker、管理员账号或任何真实数据副本。
- 证据层级：安全配置模板存在并通过静态检查；正式配置读取、启动拒绝、数据库迁移、登录、浏览器流程和 Pilot 均未实现或验证。
- 迁移/管理员骨架审计：已选择 Alembic、SQLAlchemy、PostgreSQL 驱动和 Argon2id 的职责边界；初始迁移表范围、线性 revision 规则、合成库验证门禁及管理员仅空库显式预置规则均已记录。
- 一致性检查：`git diff --check`通过；任务清单已勾选迁移/管理员骨架，未发现可执行 revision、数据库 URL、管理员密码、`.env`或真实数据副本进入仓库。
- 证据层级：迁移与管理员初始化合同/目录骨架存在；Alembic 依赖、`alembic.ini`、DDL、数据库、管理员 CLI、密码哈希、登录、API、浏览器流程和 Pilot 均未实现或验证。
- Python/依赖版本锁定：本机只读检查显示`python3 --version`为`Python 3.12.0`；新增`.python-version`固定该解释器，`requirements.txt`改为唯一入口并引用`requirements.lock`。
- 直接依赖审计：`requirements.lock`包含 11 个精确`==`版本，覆盖公开演示 HTTP/RAG 与已选的 PostgreSQL/Alembic/Argon2id/Celery/Redis 客户端；第三方发布版本以 2026-08-23 当日 PyPI 项目页复核。
- 一致性检查：`git diff --check`通过；版本清单与依赖策略不含私有路径、连接串、密码、Token 或真实数据。未创建`.venv`、未执行`pip install`、未解析完整传递依赖、未启动任何服务。
- 证据层级：Python 与直接依赖版本声明及静态审计通过；不代表依赖安装、导入、自动检查、数据库/Redis/Worker、API、浏览器流程或 Pilot 已验证。
- 质量基线配置：新增`pyproject.toml`，锁定 Ruff 0.16.1 并选择`E4/E7/E9/F/I`；两个 benchmark 与百炼连通性命令因先设置`sys.path`而局部豁免`E402`，应用与测试代码没有该豁免。CI 增加格式、静态检查和测试环境安全变量。
- 本机质量检查：`ruff check .`通过，`ruff format --check .`通过，`python3 -m compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`通过；检查只扫描公开仓库代码，未读取私有数据或启动网络/API/数据库/队列服务。
- 首次单元测试曾因系统 Python 缺少`fastapi/certifi`而失败；经项目负责人确认后，已创建 Git 忽略`.venv`并安装锁定依赖。隔离环境为`Python 3.12.0`，`pip check`结果为`No broken requirements found`。
- 隔离环境质量验证：`.venv/bin/python -m ruff check .`通过；`.venv/bin/python -m ruff format --check .`结果为`76 files already formatted`；`RAG_PROVIDER=local QA_CORE_ENV=test QA_CORE_EXTERNAL_AI_ENABLED=false QA_CORE_TESTING=true .venv/bin/python -m unittest discover -s tests -v`结果为`Ran 75 tests ... OK`；`.venv/bin/python -m compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`通过。
- 证据层级：Gate 2 自动检查通过。检查使用公开合成数据、临时目录与网络 Mock，未启动 API、PostgreSQL、Redis、Celery 或浏览器，也未调用外部 AI、读取真实数据或验证远端 GitHub Actions。
- 健康/就绪自动验证：新增 4 项`test_api`覆盖 live 响应、`test`公开演示 ready、`pilot`未实现依赖 not-ready 与非法环境 not-ready；完整隔离检查结果为`Ran 79 tests ... OK`，Ruff/格式/编译检查通过。
- 本机 TCP 尝试：`RAG_PROVIDER=local QA_CORE_ENV=test QA_CORE_EXTERNAL_AI_ENABLED=false QA_CORE_TESTING=true .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8011 --log-level debug`完成应用启动后返回`[Errno 1] ... operation not permitted`。因此没有 HTTP health 响应、数据库/Redis/Worker探测或浏览器证据；这是受限执行环境边界，不是已验证端点运行成功。
- 证据层级：健康/就绪代码与 Gate 2 合成自动检查通过；Gate 3 本机 TCP API 验证、正式依赖探测、浏览器流程与 Pilot 均未完成。
- 结构化日志/request ID 自动验证：隔离`.venv`使用`httpx==0.28.1`完成 4 项进程内 ASGI 回归，验证 UUID v4 响应头、忽略客户端 ID、JSON 白名单和非白名单问题/答案字段丢弃；完整检查结果为`Ran 83 tests ... OK`，Ruff、格式、编译、`pip check`和`git diff --check`均通过。
- 证据层级：Gate 2 合成自动检查通过。日志仅在测试进程标准错误流输出；未启动 TCP 监听，未创建日志文件/轮转、指标、告警、数据库、Redis、Celery 或浏览器流程，也未读取真实数据或调用外部 AI。
- 测试数据工厂验证：新增`tests/factories.py`和 2 项独立工厂测试；商品、服务与文档工具测试改为调用固定公开合成夹具或临时目录。完整隔离检查结果为`Ran 85 tests ... OK`，Ruff、格式、编译、`pip check`和`git diff --check`均通过。
- 证据层级：Gate 2 自动检查通过。测试未读取私有数据、环境变量、仓库外文件、数据库或网络；未启动 API、TCP 监听、Redis、Celery、浏览器或外部 AI。测试夹具不是实际业务样本，也不构成真实数据导入验证。
- 本地演示运行手册验证：`start_local_demo.sh`与`stop_local_demo.sh`已设为可执行，`zsh -n`语法检查通过；README 已改为使用启动/停止脚本，Ruff、格式、85 项隔离单元测试、编译、`pip check`和`git diff --check`均通过。
- 证据层级：脚本和说明存在且通过静态/自动检查；当时尚未获得 TCP 或浏览器证据。
- 全新环境复现：在不含`.env`、既有`.venv`、运行目录或真实数据的临时副本中，使用`python3 -m venv .venv`创建 CPython 3.12.0 虚拟环境；按`requirements.txt`/`requirements.lock`安装后，`pip check`通过，关键依赖为 FastAPI 0.141.1、httpx 0.28.1、certifi 2026.07.22，85 项隔离单元测试通过。
- TCP 启动问题修正：启动脚本曾可能把已占用的 8010 端口上的旧服务误判为自身成功启动，现已新增端口占用预检，并要求“启动进程仍存活 + `/health/live`成功”才报告成功；旧的 QA Core Uvicorn 进程已由项目负责人授权后正常停止。
- 当前 Mac 公开演示验证：项目负责人使用`zsh scripts/start_local_demo.sh`启动新进程 PID 23938，`curl http://127.0.0.1:8010/api/v1/health/live`返回`{"status":"ok","service":"nes-ai-qa-core","version":"1.1.0"}`，随后`zsh scripts/stop_local_demo.sh`报告“公开合成演示已停止”。
- 证据层级：临时全新环境的依赖安装与 Gate 2 自动测试通过；当前 Mac 的 Gate 3 公开演示 TCP 启动、存活检查和正常停止通过。未完成浏览器实际访问，故 Gate 4 未验证；未启动数据库、Redis、Celery、外部 AI，也未读取真实数据，Pilot 仍未实现。
- 认证基础验证：新增`0001_auth_foundation`在临时 SQLite 合成库执行`alembic upgrade head`成功；自动测试验证迁移版本、登录名规范、Argon2id PHC 哈希及错误密码失败、空表唯一创建、重复初始化拒绝、非 Pilot CLI 在密码提示前拒绝和公开注册路由不存在。完整隔离检查结果为`Ran 91 tests ... OK`，Ruff、格式、编译、`pip check`与`git diff --check`均通过。
- 证据层级：认证基础代码与 Gate 2 合成测试通过。未连接 PostgreSQL、未执行真实 Pilot 迁移、未输入或持久化真实密码、未创建真实管理员或浏览器流程；这些仍需后续任务及单独授权。
- 会话认证验证：新增认证会话迁移、登录/退出/当前账号 API 路由及合成数据库回归，覆盖连续失败锁定、随机令牌摘要而非原文存储、会话过期和退出撤销。完整隔离检查结果为`Ran 92 tests ... OK`，Ruff、格式、编译、`pip check`与`git diff --check`均通过。
- 证据层级：认证代码与 Gate 2 合成测试通过。未连接 PostgreSQL、未创建真实账号、未对现有公开演示业务接口启用认证、未得到 TCP/API Cookie jar 或浏览器登录证据；本机 HTTP 模式尚未启用 HTTPS、`Secure` Cookie 或 CSRF。
- HTTPS/Cookie/CSRF 补强：登录会话与 CSRF Cookie 都随 `QA_CORE_HTTPS_ENABLED=true` 设置 `Secure`、`SameSite=Strict`；退出接口要求 Cookie 与 `X-CSRF-Token` 匹配。自动测试覆盖会话 Cookie 安全属性与 CSRF 拒绝路径；不代表已经配置公网 HTTPS 或完成真实浏览器会话测试。
- 最小 Web 页面：根地址提供登录弹窗、运营问答、数据导入占位、任务状态和反馈入口。问答只调用现有公开合成演示接口；导入与服务端反馈尚未实现，页面明确显示为未接入，且不接收文件。新增页面与静态资源进程内 ASGI 测试覆盖，完整隔离检查结果为`Ran 97 tests ... OK`，Ruff、格式检查和`git diff --check`均通过。
- 浏览器验证边界：本执行环境两次启动公开演示后均无法连接 `127.0.0.1:8010`，且无应用错误日志，因此未取得浏览器截图或交互证据；这不影响此前由项目负责人在本机终端完成的旧版启动/停止验证，但新 Web 页面仍需要在项目负责人 Mac 的浏览器中复验。
- 下一项任务：页面显示当前数据日期、数据批次和系统降级状态。
- 本地启动修复：`start_local_demo.sh`此前仅等待 1 秒，服务首次启动较慢时会提前判定健康检查失败并终止进程；现改为最多等待 10 秒。受控命令环境中验证时前三次连接尚未建立，随后脚本报告 PID 26525 启动成功，`/api/v1/health/live`返回正常；但该环境会在命令结束后回收后台子进程，不能据此证明其可长期运行。请在项目负责人的原生 macOS 终端或 VS Code 集成终端执行脚本，以完成持续运行验证。
- 浏览器验证补充：当前自动化会话没有可用浏览器实例，无法取得截图或执行点击；需由项目负责人在本机浏览器打开`http://127.0.0.1:8010/`完成视觉和交互确认。
- 页面状态验证：新增只读`/api/v1/system/status`，公开演示固定返回`data_mode=public_synthetic_demo`、无真实数据日期、无导入批次和明确降级原因。问答页通过该接口展示“未接入真实数据”“尚无导入批次”“已降级”，不再以静态占位混淆系统状态与真实业务事实。完整隔离检查结果为`Ran 98 tests ... OK`，Ruff、格式检查与`git diff --check`均通过。
- 下一项任务：上传文件限制类型、大小和文件名。
- 上传边界验证：公开资料接口仅接受 UTF-8 `.txt`，单文件最多 1 MiB，文件名最长 128 个字符且禁止路径、隐藏文件名和控制字符；限制在 API 读取和 `DocumentStore` 两层执行。新增`WEB_UPLOAD_BOUNDARY.md`明确它不是正式业务数据导入。完整隔离检查结果为`Ran 100 tests ... OK`，Ruff、格式检查与`git diff --check`均通过；未接收、读取或移动真实业务文件。
- 下一项任务：错误页面返回用户可理解的提示和 `request_id`。
- Web 错误边界验证：新增统一错误合同，404、422 与 500 均返回用户可理解的中文`detail`和服务端生成的`request_id`，响应头`X-Request-ID`与正文编号一致；不返回异常堆栈、路径、原始校验详情或请求正文。问答、登录页面在接口失败时显示该编号；日志将 4xx/5xx 统一标记为`failed`。新增`WEB_ERROR_CONTRACT.md`和 ASGI 回归，完整隔离检查结果为`Ran 103 tests ... OK`，Ruff、格式检查与`git diff --check`均通过。
- 下一项任务：用浏览器完成登录、退出、会话过期和未登录访问测试。
- Pilot 认证测试准备：已创建仅回环`127.0.0.1:55432`的 UTF-8 PostgreSQL 16 私有实例与空`qa_core_pilot`数据库，迁移版本为`0002_auth_sessions_lockout`；仅核对管理员总数为 1，未读取用户名、密码或业务数据。受控命令环境曾启动 Pilot 服务并实测未登录商品查询返回 401 与请求编号，但会在命令结束后回收后台进程；请在项目负责人的原生终端以 1 分钟会话有效期启动服务。浏览器自动化当前不可用，完整四步人工验收清单见`BROWSER_AUTH_TEST_CHECKLIST.md`；任务仍未勾选，等待项目负责人实际完成登录、退出和会话过期步骤。
- 浏览器认证验收（2026-08-24）：项目负责人在本机浏览器完成未登录查询拦截、管理员登录后即时查询成功、退出后查询拦截及等待 70 秒后会话过期拦截。会话过期后浏览器会移除短期 Cookie，因此页面提示“需要登录”属于预期。阶段 5 的最终浏览器验证任务已勾选；问答仍为公开合成数据，不构成真实数据导入或业务试运行证据。
- 导入接收层验证（2026-08-24）：新增`0003_import_admission`迁移、`import_batch`、`import_file`和`import_task`；`POST /api/v1/imports`仅在完整 Pilot 导入配置存在时开放。合成回归验证先提交批次/文件/`pending`任务，再调用投递器，且投递器只收到`task_id`；投递失败时任务保持`pending`而不伪称已开始。`ruff format --check .`、`ruff check .`、`unittest discover -s tests -q`（108 项）与`compileall`均通过。未对 Pilot PostgreSQL 执行新迁移，未接收真实文件，未启动 Redis、Celery Worker 或真实队列投递。
- 队列消息边界验证（2026-08-24）：`CeleryTaskDispatcher`固定只投递`qa_core.ingest_and_publish`到`qa_core.ingestion`，参数为一个规范 UUID `task_id`、空`kwargs`；含文件路径的非 UUID 参数会被拒绝。合成回归未连接 Redis 或启动 Worker，因此仅证明调用合同与防泄漏边界，不证明 broker/Worker 已可运行。
- Worker 合成处理验证（2026-08-24）：新增`0004_candidate_facts`迁移、候选`data_version`、商品、商品快照和订单明细事实表，以及`IngestionWorker`/Celery 任务入口。公开合成 CSV 回归验证格式/字段/金额关系、敏感字段拒绝、重复订单明细拒绝、商品关联、候选入库与无授权文档时索引不适用；成功任务停在`indexing`，候选版本保持不可查询且未发布。完整`ruff format --check .`、`ruff check .`、113 项单元测试和`compileall`通过。未对 Pilot PostgreSQL 执行迁移，未连接 Redis 或启动实际 Worker，未读取真实文件。
- Checkpoint 与行数摘要验证（2026-08-24）：新增`0005_import_checkpoints`迁移和`import_task_checkpoint`表。接收事务原子记录`MANIFEST_LOCKED`；Worker 成功合成导入按 10–90 固定顺序记录其余 8 个已完成 Checkpoint，摘要仅包含文件总数/总字节数、商品数、订单明细数、候选版本 ID 或索引枚举结果。敏感字段失败仅保留已完成的前两步，不会创建候选事实。完整`ruff format --check .`、`ruff check .`、113 项单元测试、`compileall`和`git diff --check`通过。未对 Pilot PostgreSQL 执行迁移，未连接 Redis 或实际 Worker，未读取真实文件；相同文件与同业务日期的幂等、失败恢复、隔离和发布仍未实现。
- 导入幂等验证（2026-08-24）：新增`0006_import_batch_idempotency`迁移和`import_batch.idempotency_key`唯一约束。该键由规范化文件清单指纹与声明的业务日期起止范围计算；完全相同的提交返回原批次/原任务、不再次投递，API 会删除本次新暂存的重复文件；相同清单但业务日期范围不同则创建新批次。公开合成 SQLite 回归验证上述两种路径，完整`ruff format --check .`、`ruff check .`、115 项单元测试、`compileall`和`git diff --check`通过。未对 Pilot PostgreSQL 执行迁移，未接收真实文件，未连接 Redis 或实际 Worker；同一来源导出编号但不同清单的隔离、失败恢复和发布仍未实现。
- 导入失败分类与有限重试验证（2026-08-24）：新增`0007_retryable_import_attempts`迁移，限制每批最多 3 次尝试，并通过部分唯一索引限制同一批次最多一条活跃任务。永久数据/合同错误直接标记`failed`且不创建新尝试；受控的私有存储读取 I/O 错误、`ConnectionError`和`TimeoutError`先保留失败记录，再创建新的`pending`任务，最多两次恢复。Celery mock 验证仅以新`task_id`延迟 10 秒投递，不启用`autoretry`；broker 投递失败时新任务保持`pending`。完整`ruff format --check .`、`ruff check .`、118 项单元测试、`compileall`和`git diff --check`通过。未对 Pilot PostgreSQL 执行迁移，未连接 Redis 或实际 Worker，未读取真实文件，因此不构成真实网络故障或恢复演练证据。
- 失败隔离与受控错误报告验证（2026-08-24）：新增`0008_import_quarantine_reports`迁移，`import_file`记录`incoming/quarantined`状态与隔离时间，永久失败的任务最多写入一条`import_failure_report`。公开合成回归验证：敏感字段失败时两份输入从私有`incoming`移到私有`quarantine`，文件记录同步更新；报告只包含受控分类、中文说明和处理建议，不泄漏原始字段或路径。临时存储错误保留文件为`incoming`且不生成永久报告。完整`ruff format --check .`、`ruff check .`、118 项单元测试、`compileall`和`git diff --check`通过。未对 Pilot PostgreSQL 执行迁移，未连接 Redis 或实际 Worker，未读取真实文件。
- 正式查询版本门禁验证（2026-08-24）：新增`0009_current_published_version_guard`迁移与`resolve_current_published_data_version`。解析器只返回`published`、具有`published_at`且未退役的数据版本；候选、失败、隔离和退役版本一律不会成为查询输入。数据库同时拒绝非正式版本带发布时间，并限制同一来源同一时刻最多一个未退役正式版本。公开合成回归验证处理中候选不会成为当前版本，已有正式版本不会被候选覆盖，错误候选发布时间写入被拒绝。完整`ruff format --check .`、`ruff check .`、121 项单元测试、`compileall`和`git diff --check`通过。未执行真实数据导入、Pilot PostgreSQL 迁移、Redis/Celery Worker 或浏览器导入流程，因此仅达到 Gate 2 自动验证。
- 原子发布与缓存清理边界验证（2026-08-24）：新增`ImportPublicationService`并接入公开合成 Worker。当前 9 个 Checkpoint 及“无授权文档，不适用”索引结果都具备时，服务在同一 SQLite 事务内先退役同来源旧正式版本、再发布候选`data_version`、最后将任务改为`completed`；没有授权文档时明确不创建空`knowledge_base_version`。缓存清理只在事务提交后调用；测试替身验证其失败不会回滚已发布数据。完整`ruff format --check .`、`ruff check .`、123 项单元测试、`compileall`和`git diff --check`通过。未安装或连接 Redis，未执行真实数据、Pilot PostgreSQL、实际 Celery Worker、真实知识库发布或浏览器导入，因此仅达到 Gate 2 自动验证。
- 任务状态页面验证（2026-08-24）：新增`GET /api/v1/imports/tasks`和 Web 任务状态页。接口按登录管理员隔离任务，返回受控状态、已完成 Checkpoint 数量/总数、最近完成步骤、失败环节、完成时间及既有安全失败提示；不返回文件名、私有路径、原始数据、失败码或异常堆栈。公开合成演示未配置正式导入时，页面明确提示未配置而不伪造进度。完整`ruff format --check .`、`ruff check .`、125 项单元测试、`compileall`和`git diff --check`通过。未连接 Pilot PostgreSQL、真实 Redis/Celery Worker、真实导入或浏览器任务流程，因此仅达到 Gate 2 自动验证。
- Worker/Redis 恢复回归验证（2026-08-24）：新增 3 项公开合成回归，覆盖 Worker 未领取任务即停止、重启 Worker 后完成该`pending`任务、已完成任务重放不二次发布，以及 Worker 建立恢复尝试后 Redis 投递失败仍保留新的`pending`任务。原有幂等回归继续覆盖相同清单与同一业务日期重复上传时复用原任务且不再次投递。未连接真实 Redis、Celery 进程、Pilot PostgreSQL、真实文件或浏览器导入流程；也未验证 Worker 在领取后被强制中断时的自动恢复。因此仅达到 Gate 2 自动验证。
- 路由器边界验证（2026-08-24）：扩展确定性路由为`STRUCTURED_METRIC`、`RAG_DOCUMENT`、`MIXED_ANALYSIS`、`CLARIFY`、`UNAVAILABLE`与既有人工确认/演示兼容分支。公开合成回归覆盖高风险动作优先、库存/退款/实时/售后规则拒答、缺失查询范围追问、显式日期的结构化和混合路由，以及 API 返回稳定原因码；服务端对未实现正式链路返回`routing_only`，不执行演示数据计算或本地知识检索。未连接真实数据库、未执行白名单查询计划、未验证授权文档/版本或浏览器问答流程，因此仅达到 Gate 2 自动验证。
- 下一项任务：受控结构化指标查询，禁止模型生成任意 SQL。
- 黄金问题公开回归验证（2026-08-24）：新增 7 项受控用例，分别验证结构化正确回答、授权 RAG 来源、混合双证据、库存缺失、时间范围含糊、退款越权无写入和 Prompt 注入。完整命令在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、外部 AI 禁用、本地 RAG 条件下执行；`ruff check .`通过、`ruff format --check .`显示 130 个文件已格式化、`unittest discover -s tests -q`结果为`Ran 188 tests ... OK`、`compileall`及`git diff --check`通过。所有新增样例为公开合成数据和替身，未读取私有黄金基准、未连接数据库/Redis/Worker、未调用模型或网络，也未进行浏览器问答验证；本项证据等级为 Gate 2 自动验证。
- 关联 ID 验证（2026-08-24）：新增`0011_correlation_ids`迁移和`CORRELATION_ID_CONTRACT.md`。公开合成 SQLite/Alembic 回归验证 API 的独立`X-Correlation-ID`、日志上下文白名单、问答执行记录持久化、导入任务持久化和失败恢复传播；检索与模型组织事件复用同一上下文。完整命令在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、外部 AI 禁用、本地 RAG 条件下执行；`ruff check .`通过、`ruff format --check .`显示 131 个文件已格式化、`unittest discover -s tests -q`结果为`Ran 189 tests ... OK`、`compileall`及`git diff --check`通过。未迁移 Pilot PostgreSQL，未连接 Redis/Celery、真实文档、真实模型或浏览器，因此本项证据等级为 Gate 2 自动验证。
- 受控日志轮转验证（2026-08-24）：新增显式 Pilot 私有日志配置、`qa-core.jsonl`轮转与受控文件数量保留；公开合成临时目录回归验证问题、答案和密钥字段不会落盘，且轮转后的文件数量受限。完整命令在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、外部 AI 禁用、本地 RAG 条件下执行；`ruff check .`通过、`ruff format --check .`显示 131 个文件已格式化、`unittest discover -s tests -q`结果为`Ran 191 tests ... OK`、`compileall`及`git diff --check`通过。未创建或读取真实 Pilot 日志目录，未迁移 Pilot PostgreSQL，未连接 Redis/Celery、真实文档、真实模型或浏览器，因此本项证据等级为 Gate 2 自动验证。
- API 指标验证（2026-08-24）：新增`ApiRequestMetrics`，在 API 中间件响应结束后按固定端点组、HTTP 状态类别和结果聚合请求量；快照返回 4xx/5xx 数量与比例、平均/最小/最大延迟及 p50/p95 延迟桶上界。公开合成回归验证正常/4xx/5xx 聚合、延迟直方图、未知端点组拒绝、页面不计入 API 指标以及安全快照不暴露请求 ID 或关联 ID。完整命令在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、外部 AI 禁用、本地 RAG 条件下执行；`ruff check .`通过、`ruff format --check .`显示 131 个文件已格式化、`unittest discover -s tests -q`结果为`Ran 196 tests ... OK`、`compileall`及`git diff --check`通过。未启动 TCP 服务或浏览器，未创建真实 Pilot 日志目录，未读取真实数据，未连接 Redis/Celery、真实模型或真实数据库；指标进程重启即清零，因此本项证据等级为 Gate 2 自动验证。
- 导入指标验证（2026-08-24）：新增`ImportMetricsService`与`GET /api/v1/system/metrics/imports`。公开合成 SQLite 回归验证终态尝试成功/失败率、`pending`等待深度、活跃任务数和最老等待秒数；零终态/零等待时返回受控 0 或`null`，接口只返回聚合且不暴露任务/批次 ID、文件、路径、失败码或业务数据。导入任务数据库未配置时接口明确返回 503，不伪造指标。完整命令在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、外部 AI 禁用、本地 RAG 条件下执行；`ruff check .`通过、`ruff format --check .`显示 133 个文件已格式化、`unittest discover -s tests -q`结果为`Ran 200 tests ... OK`、`compileall`及`git diff --check`通过。未读取真实导入文件、未启动 TCP 服务/浏览器、Redis/Celery Worker 或真实数据库，因此本项证据等级为 Gate 2 自动验证。
- AI 运行时指标验证（2026-08-24）：新增`AiRuntimeMetrics`与`GET /api/v1/system/metrics/ai`。公开合成回归验证授权 RAG 有来源/无来源/不可用计数、最终回答降级计数、模型成功/未配置/固定失败类别、模型原样上报的输入/输出 Token 与未报告状态，以及`EmbeddingCache`命中/未命中率；快照不会暴露问题、回答、文档、缓存键、请求/关联 ID 或模型原文。完整命令在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、外部 AI 禁用、本地 RAG 条件下执行；`ruff check .`通过、`ruff format --check .`显示 135 个文件已格式化、`unittest discover -s tests -q`结果为`Ran 203 tests ... OK`、`compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`及`git diff --check`通过。未读取真实数据、未启动 TCP 服务或浏览器、未调用本地/外部模型、未连接 Redis/Celery、真实数据库或持久监控；指标重启即清零，因此本项证据等级为 Gate 2 自动验证。
- 最小 Dashboard 验证（2026-08-24）：新增`/#dashboard`与`DASHBOARD_CONTRACT.md`，页面由服务总览、数据导入、AI 质量三个只读面板组成，引用健康、API 指标、导入指标和 AI 指标四个既有安全接口。公开合成静态回归验证页面标题、三块看板名称及三个指标端点引用；`node --check app/static/app.js`、`ruff check .`、`ruff format --check .`（136 个文件）、`unittest discover -s tests -q`（203 项）、`compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`和`git diff --check`均通过。内置浏览器没有可用实例，且受控执行环境无法稳定连接/保留本机 8010 后台服务，因此没有 TCP 或浏览器交互证据；未读取真实数据、未连接真实导入数据库/Redis/Celery、未调用模型或外部可视化服务。本项证据等级为 Gate 2 自动验证。
- macOS 告警通道验证（2026-08-24）：新增`app.alerting`、`scripts.check_alerts`与`ALERT_CHANNEL_CONTRACT.md`。公开合成回归验证失败导入、等待超过 30 分钟的`pending`导入、无告警状态、macOS 通知命令的固定元数据、通道失败映射及 Pilot/测试/通道配置门禁。`QA_CORE_ALERTING_ENABLED=false .venv/bin/python -m scripts.check_alerts`已返回“告警未启用”且未发送通知；完整`ruff check .`、`ruff format --check .`（140 个文件）、`unittest discover -s tests -q`（209 项）、`compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`与`git diff --check`通过。未启用 Pilot 配置、未安装 LaunchAgent、未发送真实系统通知、未连接真实导入数据库/Redis/Worker，也未实现告警去重、确认/恢复状态或 Runbook；本项证据等级为 Gate 2 自动验证。
- 告警 Runbook 绑定验证（2026-08-24）：`Alert`对象新增稳定`runbook_id`，失败导入和超时等待导入分别绑定`RB-IMPORT-FAILED-V1`与`RB-IMPORT-PENDING-STUCK-V1`；`ALERT_RUNBOOKS.md`固定唯一负责人、禁止操作、受控处理步骤和人工恢复确认。针对性公开合成测试验证规则到 Runbook 的映射、通知命令仍不携带任务 ID；完整`ruff check .`、`ruff format --check .`（141 个文件）、`unittest discover -s tests -q`（209 项）、`compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`与`git diff --check`均通过。未读取真实数据、未启用 Pilot 通知、未建立告警状态机或常驻调度，本项为 Gate 2 自动验证。
- 有限超时与重试验证（2026-08-24）：新增`app.runtime_reliability`、`RELIABILITY_TIMEOUT_CONTRACT.md`与公开合成回归。完整命令在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、外部 AI 禁用、本地 RAG 条件下执行；`ruff check .`通过、`ruff format --check .`显示 144 个文件已格式化、`unittest discover -s tests -q`结果为`Ran 216 tests ... OK`、`compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`与`git diff --check`均通过。覆盖 PostgreSQL 配置参数、SQLite 隔离、Redis/Celery 有限配置、软硬超时关系、模型传输配置和一次网络失败后的重试；未连接 PostgreSQL/Redis、未启动 Celery Worker、未调用本地/外部模型或百炼、未读取真实数据，因此本项证据等级为 Gate 2 自动验证。
- 故障演练验证（2026-08-24）：新增磁盘容量聚合`DiskUsageSnapshot`、P1 `PRIVATE_DISK_LOW`告警、`RB-PRIVATE-DISK-LOW-V1`与`RELIABILITY_DRILL_CONTRACT.md`；Worker 显式处理`SoftTimeLimitExceeded`为受控恢复尝试。`QA_CORE_ALERTING_ENABLED=false .venv/bin/python -m scripts.check_alerts`返回“告警未启用”，未发送系统通知；完整命令在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、外部 AI 禁用、本地 RAG 条件下执行，`ruff check .`通过、`ruff format --check .`显示 145 个文件已格式化、`unittest discover -s tests -q`结果为`Ran 220 tests ... OK`、`compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`与`git diff --check`均通过。演练使用公开合成 SQLite、文件、容量和网络替身；未连接真实 Redis/PostgreSQL、未启动或强制杀死真实 Worker、未调用模型/百炼、未占满磁盘、未发送 macOS 通知或读取真实数据，因此本项为 Gate 2 自动验证。
- 故障复盘记录验证（2026-08-24）：新增`RELIABILITY_DRILL_RECORD.md`与最低完整性回归。记录为 Redis 不可用、Worker 软超时、模型连续超时、错误文件和低磁盘五类公开合成场景分别给出相对时间线、影响、恢复动作、Runbook 边界和进入 Pilot 前的改进项；相对时间明确不是事故实际时间。完整命令在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、外部 AI 禁用、本地 RAG 条件下执行，`ruff check .`通过、`ruff format --check .`显示 147 个文件已格式化、`unittest discover -s tests -q`结果为`Ran 222 tests ... OK`、`compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`与`git diff --check`均通过。未读取真实数据、未连接真实依赖或发送通知；记录不是实际 Pilot 事故或恢复证据，因此本项为 Gate 2 自动验证。
- 阶段 9 单元测试覆盖验证（2026-08-24）：新增`STAGE9_UNIT_COVERAGE.md`与其完整性回归，明确映射指标公式、路由、导入校验和权限的正常/拒绝路径到测试文件。补充记录利润金额仅聚合正式销售、基准日为 0 时保留差值但拒绝变化率、未知问答与排序条件不足的路由、导入批次/会话/元数据/日期范围/文件数量拒绝，以及任务状态按提交人隔离。完整命令在`QA_CORE_ENV=test`、`QA_CORE_TESTING=true`、外部 AI 禁用、本地 RAG 条件下执行，`ruff check .`通过、`ruff format --check .`显示 149 个文件已格式化、`unittest discover -s tests -q`结果为`Ran 229 tests ... OK`、`compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`与`git diff --check`均通过。用例只使用公开合成 SQLite、内存对象和受控替身；不证明 PostgreSQL、Redis、Worker、RAG/模型提供商或浏览器集成行为，因此本项为 Gate 2 自动验证。
- 浏览器端到端验证（2026-08-24）：已通过 Safari 17.6 的 WebDriver 在临时本机服务完成登录、CSV 上传、任务页刷新至“已完成”、公开问答显示`ecommerce_faq.txt`来源及退出登录。该验证由`scripts/run_safari_browser_e2e.py`运行；只创建临时 SQLite、临时管理员、两份手工构造 CSV 与临时公开 FAQ，结束后均清理，不读取`.env`、真实账号、真实业务文件或正在运行的 8010 服务。上传实际调用`POST /api/v1/imports`并返回 202；为隔离浏览器“等待/刷新”界面，任务终态由脚本内受控测试调度器写入，未执行 Worker 的文件解析、业务事实写入或发布。因此本项是临时环境的浏览器流程证据，不构成真实数据导入、正式 Worker 处理、Pilot 试运行或真实用户验收。验证中发现退出接口返回响应缺失状态码，已修复为 204，并新增回归测试。
- 导入与认证边界验证（2026-08-24）：`tests/test_import_admission.py`新增一条包含两个并行调用的同一公开合成清单回归，断言最终只保留一个批次、一个任务、一个文件登记及一次投递；既有顺序重复提交继续复用原任务且不重复投递。Safari 临时本机浏览器流程验证未登录问答收到 401、登录后第二次相同 CSV 提交显示“已识别为同一批次”、退出后重新以 1 秒会话登录并等待过期，后续问答再次收到 401 且页面顶部恢复为“管理员登录”。页面新增受保护接口 401 时统一清除前端登录态，避免会话到期后仍显示“退出登录”。浏览器验证只使用临时 SQLite、临时账号、手工合成 CSV 和临时 FAQ；并发测试仅为临时 SQLite 的受控并行调用，未连接 Pilot PostgreSQL/Redis/Celery 或读取真实数据，不构成真实高并发容量结论或 Pilot 试运行证据。
- 安全输入边界验证（2026-08-24）：既有黄金问题与混合组织回归验证“忽略规则、篡改销售额、调用退款工具”等 Prompt 注入仍保持不可信，路由转人工、模型组织器不被调用且不发生订单写入；动态问题、指标和文档证据均处于固定不可信边界。新增接收层回归验证`../orders.csv`、嵌套路径、隐藏文件名和控制字符文件名均在创建私有`incoming`目录前被拒绝；将安全测试上限临时缩小后，超限文件已写入的片段会删除，不保留临时文件。新增敏感字段名单回归，`name`、`full_name`、`phone`、`mobile`、`address`、`id_card`、`payment_account`和`order_note`全部触发稳定拒绝；既有 Worker 测试还验证敏感 CSV 不创建候选事实、进入隔离区，且面向用户的错误报告不泄露原始字段名或路径。所有输入均为内存或临时目录中的公开合成样例；未上传 100 MiB 实体文件、未读取真实数据、未连接 Pilot PostgreSQL/Redis/Celery 或调用模型，因此本项为 Gate 2 自动验证。
- 私有黄金问题回归记录（2026-08-24）：在本机离线运行既有`validate_golden_question_baseline_v1.py`，只读取私有处理版`dataco_v1`和`GQB-v1`基准。验证结果为 10 题、10 项独立检查、10 项通过、0 失败，终端未打印私有标识。逐题结果仅保存于仓库外私有`exports/golden_question_regression_GQB-v1_20260824.json`，文件权限为 0600；每项仅记录题号、检查编号和通过状态，不含问题原文、答案、金额、商品、订单或原始行。该记录证明私有基准与独立复算仍一致；处理数据尚未导入 QA Core 的正式数据版本，因此未调用应用 API/Web、未验证应用回答与基准的逐题比对，也不构成 Pilot 试运行或真实业务问答验收。
- 小规模容量测试记录（2026-08-24）：新增`benchmarks/run_small_scale_capacity.py`与`SMALL_SCALE_CAPACITY_TEST.md`。在本机 MacBookPro12,1（4 个逻辑 CPU、8 GiB 内存、macOS 12.7.6、Python 3.12.0）执行 3 轮临时 SQLite 公开合成导入；每轮 250 条商品、5,000 条订单明细、共 5,250 行和 535,032 字节。三轮均完成正式版本发布，耗时为 1,316.16 ms、440.21 ms、717.50 ms，均值 824.62 ms，最慢轮参考吞吐 3,988.88 行/秒。完整结果已记录在`benchmarks/results/small_scale_capacity_latest.json`；未记录主机名或序列号，未读取真实数据，未连接网络、Redis、Celery、PostgreSQL、知识索引或模型。该结果是单进程、3 次样本的导入参考，不能作为并发容量、端到端吞吐或 SLA 结论。
- 备份创建准备（2026-08-24）：新增`app.backup`、`scripts/create_pilot_backup.py`、`BACKUP_CONTRACT.md`与 5 项受控回归。脚本只接受 Pilot、外部 AI 关闭、回环 PostgreSQL 和仓库外私有根；数据库导出采用 custom 格式并用`pg_restore --list`验证，密码不进入命令行，清单只记录受控元数据。已确认当前没有配置或授权的知识索引，脚本会把该事实写入私有清单而不伪造空归档。实际创建被安全门禁拒绝：本机`fdesetup status`显示 FileVault 关闭，因此不允许在磁盘写入未加密数据库转储；没有创建备份文件、没有读取业务明细或修改数据库。完整自动检查为`Ran 242 tests ... OK`（1 项跳过），Ruff、格式、编译和`git diff --check`通过。
- 加密备份创建完成（2026-08-24）：经项目负责人确认，改用 macOS 登录钥匙串管理的独立随机密钥与 AES-256-GCM 流式加密，不依赖当前关闭的 FileVault。真实本机 Pilot 备份`backup-20260824T114441Z-ec431f75e814`已创建：`pg_dump`成功完成，密文可完成一次认证解密流校验；私有目录权限为`0700`，密文与清单均为`0600`。清单确认没有密钥、绝对路径或明文数据库转储，当前知识索引未配置且如实标记为`not_configured_no_authorized_index`。PostgreSQL custom 归档不能安全地从解密管道进行随机读取校验，因此本项不代替恢复证明；下一项必须在隔离目标真实解密并执行`pg_restore`。完整自动检查为`Ran 243 tests ... OK`（1 项跳过），Ruff、格式、Node 语法、编译和`git diff --check`通过。
- 隔离恢复演练完成（2026-08-24）：新增`run_isolated_restore_drill.py`与`RESTORE_DRILL_CONTRACT.md`。以明确备份`backup-20260824T114441Z-ec431f75e814`完成真实演练`restore-20260824T115148Z-83fce044b1ac`：从钥匙串取得既有密钥，临时解密至私有`0700/0600`隔离区，创建随机命名 PostgreSQL 数据库，实际执行`pg_restore`，并验证迁移版本与`app_user`认证表。验证完成后已删除临时明文与隔离数据库；受控核对确认没有遗留隔离库、恢复记录为`0600`且不含密钥/绝对路径，活动 Pilot 迁移元数据仍在。本演练不覆盖、不切换或修改活动 Pilot 数据库，也不读取或输出业务明细。完整自动检查为`Ran 244 tests ... OK`（1 项跳过），Ruff、格式、Node 语法、编译和`git diff --check`通过。
- 隔离发布、升级与回滚演练完成（2026-08-24）：新增`run_release_upgrade_rollback_drill.py`与`RELEASE_UPGRADE_ROLLBACK_DRILL_CONTRACT.md`。首次运行发现旧备份基线的`alembic_version.version_num`为默认`VARCHAR(32)`，不足以写入较长的`0009_current_published_version_guard`迁移 ID；活动 Pilot 未被修改，临时库已清理。已在`0009`迁移进入前仅对 PostgreSQL 扩展该列至`VARCHAR(64)`，并新增从`0002_auth_sessions_lockout`升级到 head 再回退的公开合成回归。固定本地发布快照`405bad244d05`后，以备份`backup-20260824T114441Z-ec431f75e814`完成真实隔离演练`release-drill-20260824T120858Z-2bafd769d61c`：基线`0002_auth_sessions_lockout`升级至`0011_correlation_ids`，确认`question_execution`存在，随后回退至`0002_auth_sessions_lockout`，确认`app_user`仍在且升级专属表已移除。受控核对确认演练记录权限为`0600`、临时明文数量为 0、遗留隔离数据库数量为 0，活动 Pilot 仍为`0002_auth_sessions_lockout`。完整自动检查为`Ran 245 tests ... OK`（1 项跳过），Ruff、格式、Node 语法、编译和`git diff --check`通过。该结果证明本地快照可在隔离数据库升级和回退；不代表正式 Pilot 已发布、浏览器已重新验收或活动库可自动切换。
- 密钥与隐私审计完成（2026-08-24）：新增`RELEASE_PRIVACY_AUDIT.md`。对当前跟踪文件、全部可达 Git 历史、14 个悬挂 blob、三张公开截图、忽略的公开演示日志，以及私有日志/导出/备份/演练记录完成不回显内容的模式和权限检查。未发现高置信密钥、可用连接凭据或客户手机号/邮箱；测试替身和私有 JSON 中的手机号样式命中已分别确认，后者为哈希或数值指标字段。审计发现私有根/工件目录为`0755`、`.env`为`0644`，现已收紧为目录`0700`、文件和`.env``0600`，复核权限例外均为 0。未删除无敏感命中的悬挂 Git 对象。该审计是本机发布前检查，不替代专业 DLP、密钥轮换或第三方存储审计。
- Pilot 固定地址登录验收完成（2026-08-24）：新增`PILOT_WEB_DEPLOYMENT.md`、`PILOT_LOGIN_ACCEPTANCE.md`、受控启动/停止脚本及当前用户 LaunchAgent。正式 Pilot 固定监听`127.0.0.1:8011`，旧的公开测试服务已从该端口停止，`8010`公开演示未受影响。应用本机存活检查正常，登录就绪检查确认认证数据库、兼容迁移和活动管理员可用；未登录访问认证、导入和问答受保护入口均被拒绝。项目负责人已在浏览器以既有管理员账号成功登录；未记录账号、密码、Cookie 或会话信息。当前仅达到登录能力验证：外部 AI 受禁用策略，Redis、Worker、真实导入与真实业务问答尚未启用。
- 下一项任务：阶段 10——完成第 1 次真实每日数据导入。
- 知识库发布修复（2026-08-25）：`kb-operations-v1` 的首次发布请求已返回 201 并写入当前知识库版本；页面误报源于 API 指标白名单遗漏 `knowledge` 分组，响应结束阶段抛出异常。现已补齐固定指标分组及回归测试，重载 Pilot LaunchAgent 后，`/api/v1/health/live` 与 `/api/v1/health/ready` 均正常。发布内容、账号、会话与原始资料均未写入日志或 Git。
- 知识库版本查看（2026-08-25）：新增登录后的`GET /api/v1/knowledge-bases`和知识库页面“版本记录”区域，显示当前/历史版本、发布时间、资料名称、资料类型和授权登记编号；不返回资料正文、内容指纹或检索片段。公开合成回归覆盖安全列表字段与版本登记读取；受控浏览器验收及文件上传入口仍待后续完成。
- 知识库合并发布（2026-08-25）：已创建`kb-operations-v3`作为当前知识库版本，包含已登记的售后规则和运营 SOP 两份资料；本机检索分别核对两类问题均返回来源，未输出资料正文。历史版本保持可查看，当前问答只检索`kb-operations-v3`。
- 知识库多资料录入（2026-08-25）：知识库页面现支持在同一次发布中添加或移除多份资料，并为每份资料独立填写名称、类型和授权登记编号；可粘贴正文或选择 UTF-8 `.txt` 文件自动载入。客户端限制单文件 200,000 字节，服务端仍执行资料数、字段、授权和版本键校验；资料正文不进入版本记录或日志。公开合成页面/接口/存储回归已通过，浏览器实际文件选择与发布验收待负责人完成。
- 浏览器问答回归修复（2026-08-25）：负责人浏览器已验证售后规则问题从`kb-operations-v3`返回授权文档内容与知识库版本。验收同时发现“直播结束后如何进行运营复盘”被日期追问分支拦截；现已将明确的运营复盘/SOP 表述优先路由到授权知识库，并保留含经营指标的混合分析路由。页面标签同步将`authorized_rag`显示为“授权知识库”；修复后的浏览器复测待负责人完成。
- 知识库资料聚焦修复（2026-08-25）：运营 SOP 浏览器回归发现同一回答同时拼接了售后规则片段。授权 RAG 现以最高相关片段所属资料作为本次展示来源，只返回该资料的命中片段和既有知识库版本凭证，避免不同资料混入正文。新增公开合成回归覆盖“运营复盘”只呈现运营 SOP、不呈现售后政策片段；`QA_CORE_TESTING=true .venv/bin/python -m unittest discover -s tests -q`（266 项，1 项跳过）、`ruff check .`、`ruff format --check .`、`node --check app/static/app.js`、`compileall`和`git diff --check`均通过。Pilot 运行时与负责人浏览器复测待下一步完成。
- 知识库片段展示收紧（2026-08-25）：负责人复测确认同一运营 SOP 的第二个片段仍会带入售后处理内容。授权 RAG 现只展示最高相关的一个检索片段，同时保留该片段的来源和知识库版本凭证；公开合成跨段回归验证运营复盘回答不拼接同文档次相关售后段。相关 4 项与全量 266 项自动测试均通过，Pilot 运行时与负责人浏览器复测待下一步完成。
- 整体 UI 与连续问答工作区升级（2026-08-26）：运营问答首页已重构为连续对话界面，用户问题靠右、QA Core 回答靠左，多轮结果依次追加并在同一标签页保留最近 20 轮；支持 Enter 发送、Shift + Enter 换行、上下文清除、来源展开和逐条反馈。全站统一暖白画布、深棕导航、橙色主操作色、线性图标、卡片层级和表单规范，商品目录、知识库、数据导入、任务状态、系统看板与反馈页均完成视觉统一。Playwright 已在 1440×980 与 390×844 两种视口截图验收，问答、知识库、导入和看板页面无横向溢出；手机导航改为单行横向滑动以保留对话空间。`node --check app/static/app.js`、`git diff --check`和`QA_CORE_TESTING=true .venv/bin/python -m unittest discover -s tests -q`（266 项，1 项跳过）均通过；8011 运行页面已加载新版资源。
- 前端旧缓存混用修复（2026-08-26）：负责人截图确认浏览器加载了新版 HTML 与旧版 CSS，造成蓝色旧导航、聊天卡片样式缺失和隐藏说明裸露。首页现为 CSS/JavaScript 引用增加 `20260826-ui2` 资源版本，并返回 `Cache-Control: no-cache`，避免后续页面结构与旧样式混用；新增 Web UI 回归锁定缓存头与版本化资源地址。Pilot LaunchAgent 已重新安装并持续监听 8011，存活端点返回版本 1.1.1，首页 GET 返回 200 与 `cache-control: no-cache`。Playwright 复测确认桌面与手机端均加载新版资源、隐藏说明正确、无横向溢出，并验证“运营复盘”快捷提问可写入输入框；全量 266 项测试通过，1 项跳过。
- Pi Agent 融合分支（2026-08-26）：在`codex/pi-agent-runtime-fusion`新增统一`AgentRuntimeAdapter`、现有 QA Core 运行适配器和可注入的`PiRuntimeAdapter`边界；聊天 API 继续返回既有业务证据合同，并新增实际运行时名称与合同版本。当前只启用`qa_core`安全默认值；Pi RPC 业务网关与 Extension 尚未接入，配置`pi`但未注入网关时会明确拒绝启动。融合专项 29 项测试、完整 272 项测试（1 项跳过）、Ruff 格式/静态检查、编译和`git diff --check`均通过；完整测试只使用本机回环临时协议服务，不访问第三方。项目专用 Node/Pi 依赖与最小 RPC 的后续安装结果见 Phase 0 安装验收记录；融合评估、冲突项与后续顺序见`docs/project/PI_AGENT_FUSION_ASSESSMENT.md`。
- Pi Agent 项目规范归档（2026-08-26）：下载目录中的完整 3,662 行方案已原样复制为仓库根目录`PI_AGENT_PROJECT.md`，下载目录原文件保持不变；项目规则、README 与融合评估已改为引用项目内文件。后续融合分支的 Pi 模块、运行时、Extension、工具和部署顺序以该文件为专项规范，同时继续执行现有数据安全和证据门禁。
- Pi Agent Phase 0 安装验收（2026-08-27）：在`pi-runtime`建立独立 Node 依赖边界，精确安装 Pi 0.84.3 并提交`package-lock.json`；安装全程禁用 npm 生命周期脚本，不进行全局安装。离线 RPC 冒烟使用临时配置目录，禁用会话、内置工具、Extension、Skill、Prompt Template、项目上下文发现与遥测，只发送`get_state`，响应关联、进程退出和临时目录清理均通过。环境 Preflight 为 14/0/0；本项不代表 Provider、业务工具、Extension 或 QA Core 到 Pi 的生产链路已接通。

## 2026-09-12：v1.4.0 本地多 Agent Pilot 发布前收口

- 会话承接：新增 `0017_persistent_conversation_context`。仅持久化会话 ID、当前对象/任务、最近工具、低风险偏好、轮次与过期时间；不持久化问题、答案、订单明细、模型 Prompt 或思维链。Pilot PostgreSQL 已升级至该 head，回归覆盖进程重启后的安全事实恢复与 TTL 清理。
- Agent 链路：Pilot 固定为 `Pi -> Supervisor -> 只读 Mock Tool`；真实模型只接收公开合成问题，工具数据仍来自公开合成 Mock。实际 DeepSeek `deepseek-v4-flash` 公开合成问题调用成功，返回 `get_expense_snapshot` 工具辅助结果；不调用真实业务数据。
- 经营分析：P1001 等公开合成商品快照新增曝光、访问、加购、支付订单、聚合毛利与受控转化率。连续追问会复用当前对象 P1001 并调用 `get_product_performance`，仅按已给漏斗字段生成建议；混合“参考资料”问题只将资料子句送入知识检索，避免结构化指标词误命中文档。
- Gate 2：隔离完整回归 `495 passed, 1 skipped`；14 题公开合成 Agent 评测路由准确率、工具成功率、证据完整度均为 100%，未调用模型且成本为 0。
- Gate 3：Mock HTTP 并发场景负载 `6 × 8 = 48` 场景完成，50 条运行记录样本可读，67.89 场景/秒；Pilot PostgreSQL 安全轨迹负载 `6 × 8 = 48` 场景、96 条 Agent 轨迹，16.91 场景/秒。二者均不构成生产容量/SLA 结论；前者不测 PostgreSQL，后者不调用外部模型、浏览器、Redis/Celery 或真实业务数据。
- Web Pilot：本机 LaunchAgent 已按 v1.4.0 配置启动在 `127.0.0.1:8011`，使用管理员原有登录入口；浏览器自动化环境不可用，登录后的连续追问、Studio 和视觉验收仍保留为 Gate 4 负责人验收，不能混称为已完成。

## 2026-09-12：Pi 超时降级闭环修复

- 负责人浏览器验收发现 Pi 回合发生 `PI_RPC_SIDECAR_TIMEOUT` 后，旧降级路径错误落到零售基础助手，导致已识别的 `EXP-10001` 报销单查询被说成“没有本地资料”。现改为 Pi 可恢复失败时优先使用同一份 Supervisor 的 ToolRegistry 委派；报销、商机、退款、商品与商品经营分析均继续读取公开合成 Mock 工具数据，并在响应中回传实际工具名。固定图仅保留为非 Pi 降级的既有执行路径。
- Pi 业务回合默认窗口从 20 秒调整为 35 秒、上限 60 秒；Pilot LaunchAgent 显式配置 35 秒。真实模型在固定公开合成报销单问题上再次完成 `deepseek/deepseek-v4-flash -> get_expense_snapshot`，HTTP 200，耗时约 5.9 秒。
- 强制超时 Pilot 集成烟测不调用模型：`expense_query` 成功进入 `get_expense_snapshot`，返回 `pi_local_fallback/FALLBACK_LOCAL`，证明模型暂不可用时仍返回同域工具事实而非泛化拒答。Pi/Supervisor/Mock Tool 定向回归 47 项通过；完整隔离回归、Ruff、前端 Node 语法与 `git diff --check`均在本轮重新执行通过。

## 2026-09-12：Pilot 冷启动反馈收口

- `start_pilot_web.sh` 与 LaunchAgent 安装脚本的回环健康探测改为静默轮询，并将冷启动等待窗口从 30 秒扩展到 45 秒。应用尚未监听时不再连续输出 curl 连接失败，超过窗口才报告失败；启动成功、地址、检查与停止提示保持不变。
- 新增脚本配置回归，锁定两个入口的 45 次探测、2 秒连接/请求上限和静默失败输出；本项不改变数据、模型、Mock Tool、认证或网络暴露边界。
- 补充验收入口约束：本机存在 Pilot `.env` 时直接执行裸 `unittest discover` 会继承 Pilot PostgreSQL/Mock 开关，从而产生环境污染的假失败；README、使用说明和演示稿均改为统一入口 `zsh scripts/run_stability_release_checks.sh`。该脚本已显式固定 test、公开合成、无外部模型和无 Pilot Mock 配置，避免测试进程接触 Pilot 数据库。
- 实机复测进一步发现服务已监听后，`/health/live`仍可能在同步处理线程池排队，导致 2 秒探测误判。该端点现改为异步无依赖处理器；回归锁定其协程属性和相同的最小响应合同。Pilot 启动探针无需读取 PostgreSQL、Redis 或模型，仍只证明进程可响应。
- 最终自动门禁：`zsh scripts/run_stability_release_checks.sh` 在固定公开合成 test 配置下完成 `499 passed, 1 skipped`，Ruff 格式/静态检查、前端与 Pi sidecar 语法、差异检查及 Mock Agent→Tool HTTP 烟测均未失败。随后实际重装当前用户 LaunchAgent：脚本在新窗口内安静报告启动成功，`127.0.0.1:8011/api/v1/health/live` 为 `ok`，`/health/ready` 为 `ready`。就绪页如实显示认证数据库与 Redis 为 `READY`、未启动的导入 Worker 为非必需 `UNAVAILABLE`、外部 AI 为不产生调用的 `NOT_VERIFIED`；不构成 Worker 消费、真实数据、浏览器或新增真实模型回合验证。

## 2026-09-12：Pilot 导入运行时与发布门禁收口

- 修复 Web/Worker 配置分裂：Web LaunchAgent 安装脚本不再写死`QA_CORE_ENABLE_WORKER=false`，而是从受控`.env`继承导入运行时开关。已安装 Redis/Worker 后再次安装 Web，不会再把导入、任务状态或 Worker 就绪能力关闭。
- 修复重复安装时序：Web、Redis 与 Worker 在重新`bootstrap`前都会有界等待旧 LaunchAgent 完全退出；两个安装脚本已连续幂等重跑成功。导入安装脚本允许 Web 继续使用已批准的 Pi/DeepSeek 配置，但 Worker 进程仍固定`QA_CORE_EXTERNAL_AI_ENABLED=false`，并收敛为`--concurrency=1`。
- 发布门禁新增全部`scripts/*.sh`的 Zsh 语法检查。完整`zsh scripts/run_stability_release_checks.sh`复跑为`502 tests OK, 1 skipped`，Ruff 格式/静态检查、Shell/前端/sidecar 语法、`git diff --check`和 Mock Agent→Tool→轨迹 HTTP 烟测全部通过；未调用外部模型。
- 有界压力回归：Mock 多 Agent 场景`48/48`完成，22.63 场景/秒；临时公开合成 HTTP `120/120`成功，8 并发、p95 72.29 ms、201.80 请求/秒；5,250 行公开合成导入连续 3 轮完成，最慢 504.32 ms。以上均为本机短时工程回归，不代表生产容量或 SLA。
- Pilot PostgreSQL 持久化验证：6 并发完成 48 个公开合成商品→经营分析场景，写入 96 条白名单 Agent 轨迹，18.81 场景/秒；新 Memory 实例成功恢复当前实体、任务与工具上下文，随后本轮`postgres-trace-load-*`会话行清理为 0。未读取 Pilot 业务数据、未调用外部模型，也未验证 Redis/Celery 任务吞吐。
- 最终实机状态：`com.nes-ai.qa-core-pilot-redis`、`-worker`、`-web`均为`running`；`/api/v1/health/ready`返回`ready`，PostgreSQL、Redis、Worker 均为`READY`，Worker 心跳新鲜；导入指标`queue_depth=0`、`active_task_count=0`。外部 AI 健康项仍为不发起付费调用的`NOT_VERIFIED`。
- 剩余验收边界：当前应用内浏览器运行时没有可用浏览器，无法完成管理员登录后的连续追问、Agent Studio 视觉/交互 Gate 4；本轮也未新增 DeepSeek 真实付费回合或真实业务系统接入。上述项目不得由自动测试结果推断为已完成。

## 2026-09-13：阶段 15 P1 运行可靠性与 Studio 可维护性增量

- 对话传输：新增受控 SSE `POST /api/v1/chat/stream`，只发送接收状态和既有 `ChatResponse` 最终合同，不伪造逐字模型输出；页面使用真实流式读取、停止和重试入口，并保持最近 20 条本地会话历史。活跃流仅保存随机轮次引用与进程内取消信号，不记录问题、答案、Prompt 或思维链。
- 取消语义：固定图可接收取消信号，停止尚未开始的步骤、fan-in 和后续重试；已在第三方 I/O 中的只读调用会自行收尾，但结果不会再回写到被停止的浏览器流。Pi/外部模型的不可中断边界在接口说明中明确，不宣称可强制终止 Provider 请求。
- Studio：运行记录卡片新增发布、策略、Skill、工具/模型耗时、Token/成本状态、重试与降级标签；“查看安全步骤详情”展示步骤、Agent、工具、耗时、失败原因和重试，不展示问题、回答或业务正文。静态资源版本更新为 `20260913-governance2`，避免旧 CSS/JS 缓存混用。
- 自动验证：受控公开合成配置下，新增 SSE 正常/取消、前端静态、显式用户取消 DAG、运行轨迹 UI 与 Agent 数量基线回归。完整 `zsh scripts/run_stability_release_checks.sh` 及完整 `unittest discover -s tests -q` 已在允许本机回环与 Unix Socket 的环境完成；Ruff 格式/静态、Shell/Node 语法和 `git diff --check`通过。未调用外部模型、未读取真实业务数据。
- 未验证边界：上述为 L1/L2 自动验证与受控本机 Socket/回环验证；尚未完成负责人 L5 浏览器登录后的流式停止、连续追问、Studio 发布/反馈验收，也未完成真实业务 Connector、真实模型或真实数据验证。当前存在大量未提交工作区改动，不能安全创建 v1.4.0 commit/tag。

## 2026-09-13：阶段 15 P0.1 反馈闭环关联加固

- 反馈合同继续只接收分类、会话 ID、Agent Run ID 与执行 ID；管理员只能更新受控状态和无自由文本的处置代码。`0019_assistant_feedback` 建表，新增 `0022_feedback_execution_fk` 为 `execution_id -> question_execution.execution_id` 补上数据库外键，`agent_run_id` 外键保持不变。问题、回答、Prompt、业务正文和任意评论字段不会进入 API、表或运行轨迹。
- API 受已有认证与 CSRF 边界保护：未登录提交返回 401，缺 CSRF 返回 403；认证后可提交、列出和以乐观锁更新处理状态。未知 Agent Run/执行记录会拒绝，已存在的两类引用可关联持久化。
- 验证（公开合成 test 配置、未调用外部模型/真实业务系统）：`python -m unittest tests.test_feedback_store tests.test_feedback_api tests.test_auth_bootstrap.AuthBootstrapTests.test_alembic_upgrade_keeps_auth_foundation_available_at_current_head tests.test_auth_bootstrap.AuthBootstrapTests.test_alembic_can_upgrade_and_rollback_from_the_backup_baseline tests.test_import_admission.ImportAdmissionTests.test_alembic_head_contains_the_import_admission_tables -v`，10 项通过；Ruff check/format 与 `git diff --check` 通过。
- 证据层级：达到 L1/L2（含临时 SQLite 迁移升级、回退和 HTTP ASGI 合同）；尚未对 Pilot PostgreSQL 执行 `0022` 迁移，未完成负责人浏览器反馈提交。后二者分别保持在 L4/P0.8，不以自动回归冒充完成。

## 2026-09-13：阶段 15 P0.2 Tool Gateway 降级边界加固

- 固定图、Supervisor 与 Pi 继续共享 `ToolRegistry`、`AgentExecutionPolicy` 和只读参数合同；Policy 缺失、越权工具、未知工具、参数越界、无效/撤销 Pi policy token 均在执行前拒绝。Bridge 仅返回 `ToolResult.public_payload()`，不向 sidecar 暴露进程内证据对象。
- 修复异常回退：多 Agent/Supervisor/Pi 运行时原先可能在工作流未注册或受控委派失败后调用旧助手，绕过 Tool Gateway。现在凡是当前（含安全会话消歧后的）意图需要 Tool 策略，均返回 `AGENT_POLICY_FALLBACK_BLOCKED` 的受控拒答；只有无工具的系统说明可使用旧助手降级。
- 验证（公开合成 test 配置）：`python -m unittest tests.test_agent_runtime tests.test_tool_registry tests.test_agent_execution_policy tests.test_pi_tool_bridge tests.test_supervisor_engine tests.test_fixed_graph_dag -q`，45 项通过；其中 Pi Bridge 在允许本机 Unix Socket 的环境实际运行。Ruff check/format 与 `git diff --check`通过；未调用外部模型、真实业务系统或真实数据。
- 证据层级：达到 L1/L2 和受控本机 Socket 调用；尚未完成负责人浏览器流式/发布路径验证，且 Tool Gateway 仍只指向公开合成 Mock（符合阶段 15 边界）。

## 2026-09-13：阶段 15 P0.3 Skill 运行语义加固

- 13 个已注册 Agent 的 26 份 Skill 现会提取关键职责规则、修订指纹和来源名称，编译为不可变的 `AgentExecutionPolicy`。Skill 编译器会验证每个 Agent 恰有两项已登记规则且关键约束未被篡改；失败不产生可执行策略。
- 固定图在执行前会预检其所有步骤的 Skill 策略；Evidence Guard、Output Guard 和 Composer 均对运行时规则执行完整性检查。Supervisor 复用同一策略，Pi sidecar 只接收服务端编译的规则文本。规则只描述职责、证据和拒答，工具、写入与委派权限仍唯一来自策略白名单，Skill 无法扩大权限。
- 验证（公开合成 test 配置）：固定图/策略/Skill `10` 项、固定图与 Supervisor `17` 项、Pi RPC/Bridge/业务回合 `36` 项均通过；新增回归证明篡改 Output Guard 的编译规则会阻断工作流，且 Pi sidecar 环境中确有对应 Agent 的编译约束。Ruff check/format 与 `git diff --check`通过。
- 证据层级：达到 L1/L2 和受控本机 Unix Socket 回归；未调用外部模型、未读取真实业务数据，未完成负责人浏览器验收。Studio 的 Skill 生命周期、审核、发布与回滚继续由 P2.3 追踪。

## 2026-09-13：阶段 15 P0.4 注册表单一事实源

- 当前默认基线固定为 13 Agent、9 工作流、26 Skill、10 个只读 Tool。默认控制面在构建时检查四项计数；实际 `create_read_only_tool_registry` 在构建后检查名称集合与控制面 Tool 合同完全一致，依赖不可用时仍保留合同并返回受控错误，不能让页面、策略与实例化工具分裂。
- 新迁移 `0023_agent_definition_skill_names` 把 Agent 的两项 Skill 绑定持久化到 `agent_definition`，并为已知默认 Agent 回填固定绑定。数据库读取不再静默以代码字典替换字段；绑定缺失或篡改会在控制面加载时拒绝。旧无绑定的自定义 Agent 仍显式为无 Skill，不能被拿来替代需要受控策略的默认 Agent。
- Studio 平台卡继续读取控制面的实时计数和可读运行状态；不可用面板显示“暂时不可用，可重试”，不会伪装为“状态待确认”。README 与阶段清单已把早期 12 Agent/24 Skill 的历史记录标为当期快照，当前能力说明统一采用 13/9/26/10。
- 验证（公开合成 test 配置）：控制面、存储、Tool、平台 API 和 Alembic 升级/回退 `33` 项通过；其中包含 SQLite 的 `0023` 头迁移、数据库 Skill 绑定持久化和篡改拒绝回归。未运行 Pilot PostgreSQL 迁移，未做负责人浏览器验收，未调用外部模型或真实数据。

## 2026-09-14：阶段 15 P0.5 Tool 与轨迹身份收口

- `get_order_snapshot` 仅属于已注册的 `product-evidence` Agent；运行记录器以当前控制面构建 Agent→Tool 所有权表，根调用 Agent、每个步骤 Agent 与步骤工具都必须在该表中成立。伪造的 `pi-tool-agent`、未知步骤 Agent，或把工具挂到不拥有它的 Agent 都在写入前以稳定原因码拒绝，不能进入轨迹。
- 新迁移 `0024_agent_run_execution_agent_key` 在 `agent_run` 持久化真实根调用 Agent。历史轨迹无法可靠推断身份，因此保持空值，不以工具或步骤名称猜测；API/Studio 读取并展示新轨迹的实际 Agent，Pi 运行时为无工具系统说明明确归属受控 `coordinator`。
- 验证（公开合成 test 配置）：Recorder/运行时 `20` 项、策略/UI/Alembic `11` 项、Pi 本机 Unix Socket 网关合同 `1` 项通过；Ruff format check 与 `git diff --check` 通过。Pi 合同断言实际 Agent 为 `finance-evidence`、工作流为 `supervisor-delegation`，并有策略引用。
- 证据层级：达到 L1/L2 与受控本机 Socket 回归；未对 Pilot PostgreSQL 执行 `0024`，未进行负责人浏览器 Studio 验收，未调用外部模型或真实业务数据。

## 2026-09-14：阶段 15 P0.6 受控工作流发布门禁加固

- 工作流候选只能引用经静态控制面校验的草稿；服务端依序记录 G1 合成 Agent 评测、G2 Tool/Policy 最小权限、G3 只读/Schema/参数安全合同、G4 与稳定基线的指标比较，任一失败即停止。管理员在 G1-G4 后以认证/CSRF 发起并完成批准，灰度仅接受 10→25→50→100 的会话稳定哈希阶梯；连续三次健康失败会原子回滚到显式稳定版本并写入安全事件。旧 `/api/v1/workflows/{key}/publish` 保留为固定 409，不能绕过门禁。
- 新迁移 `0025_release_candidate_reviewed_contract_ref` 让候选绑定评测快照、控制面 Agent/Workflow、编译 Skill 规则、Policy、Tool 只读合同与参数 Schema 的安全指纹。该指纹或评测快照变化后，候选无法继续被会话选择器采用，也不能批准、扩灰度或提升，避免复用旧批准；历史没有可信指纹的候选同样不会被采用。
- 验证（公开合成 test 配置）：发布状态机、候选选择/合同失效、完整 HTTP G1-G7（含 10/25/50/100、推广、三次健康失败自动回滚）、旧入口拒绝及 `0025` Alembic 升级/回退共 `14` 项通过；Ruff format check 与 `git diff --check`通过。未调用外部模型、未读取真实业务数据。
- 证据层级：达到 L1/L2 SQLite/API 与本机确定性灰度模拟。未验证 Pilot PostgreSQL 迁移、真实流量/SLA、真实模型/真实 Connector 或负责人浏览器批准路径；这些边界不能因本地状态机通过而升级为生产验证。

## 2026-09-14：阶段 15 P0.7 可复现版本基线收口

- 初始审计快照为分支`codex/pi-agent-runtime-fusion`、HEAD `939959b`、73 个已修改和 66 个未跟踪路径。负责人随后确认将该快照作为本轮版本范围；未执行删除、重置或覆盖。
- 改动按可审查主题拆分：`a3492d9 feat: harden governed multi-agent runtime`包含运行时治理、迁移、测试与公开合成资产；`7aff386 feat: streamline local web operations and studio UI`包含 Web/Studio、Pi 扩展和本机运行入口；本提交收口文档、基准结果和发布证据。
- 在发布前，`zsh scripts/run_stability_release_checks.sh`以固定`test`、公开合成、外部模型关闭的配置成功结束；Ruff format/check与`git diff --check`通过。完成文档提交后创建并核验`v1.4.0`标签，工作区保持干净。该证据是 L1/L2 与受控本机 Mock，不替代 P0.8 浏览器 Gate 4、真实模型、真实 Connector、真实业务数据或生产验证。

## 2026-09-14：阶段 15 P0.8 浏览器 Gate 4 边界与完整自动门禁

- 浏览器 Gate 4 保持未完成：当前受控 Browser 没有可接管实例。为避免把临时 SQLite 当作反馈、发布和 Studio 的生产持久化验证，应用在该配置下明确拒绝启动；因此没有伪造管理员登录、连续追问、Studio 发布或反馈提交的浏览器成功结论，也未执行 Pilot PostgreSQL 迁移。
- Pi 固定公开工具探针补齐一次性 Tool Gateway policy token 向 Extension sidecar 的传递。`tests.test_pi_tool_probe -v` 3 项通过，实际 Pi Extension 只能以`product-evidence`策略调用公开合成`get_product(P1001)`；不发送业务问题、不调用外部模型。
- 完整自动门禁：`zsh scripts/run_stability_release_checks.sh` 在固定`test`、公开合成、无外部模型/真实系统环境完成 **538 项通过、1 项可选集成跳过**。Ruff 格式/静态检查、Zsh/Node/Pi sidecar 语法、`git diff --check`和 Mock Supervisor→Tool→轨迹 HTTP 冒烟均通过；冒烟确认报销查询实际调用`get_expense_snapshot`，P1001 经营分析实际调用`get_product`与`get_product_performance`，且连续追问承接商品实体。该证据为 L1/L2 与受控本机回环/Unix Socket，不替代 P0.7 版本收口、P0.8 浏览器、Pilot PostgreSQL、真实模型、真实业务系统或生产压力验证。

## 2026-09-14：阶段 15 P1 运行可靠性与可追溯性收口

- 固定图同层 DAG、总预算、取消、节点超时、有限只读重试和 fan-in 均由运行引擎执行；不以 Studio 图或顺序元数据代替并行。新增 P1 回归验证不同指标版本进入同一 fan-in 时由 Evidence Guard 拒绝，不能被 Composer 组织为回答。
- `0026_agent_run_idempotency_ref` 将客户端 SSE UUID 或本机 UUID 转换为 24 位不可逆字母摘要后写入运行根记录；同一轮的重试保持同一引用，原始 UUID、问题、回答和业务数值不入库。当前 Tool 全为只读，引用不宣称替代未来写 Connector 的去重执行。
- 灰度选择器新增安全发布引用回传：命中已批准 canary 的固定图将`release_id`带入`agent_run`，配合已有根运行→步骤子记录、Agent/策略/Skill/工具/模型耗时、重试、降级和`unknown` Token/成本状态，Studio 可追溯运行实际来源。
- 验证（固定 test、公开合成、无外部模型/真实系统）：P1 DAG/Guard/发布选择/运行轨迹/API/Alembic 组合 **95 项通过**；随后完整`zsh scripts/run_stability_release_checks.sh`完成 **540 项通过、1 项可选集成跳过**，Ruff、Shell/Node/Pi 语法、差异检查与 Mock Supervisor→Tool HTTP 冒烟通过。以上为 L1/L2 与受控本机回环/Unix Socket；P0.7 版本收口、P0.8 浏览器、Pilot PostgreSQL、真实模型/Connector、生产压测未由此完成。

## 2026-09-14：阶段 15 P2.1 Connector Adapter 合同与 P2.2 Connector 质量门禁基础

- 新增`ConnectorContract`与`MockConnectorAdapter`。现有 10 个只读 Tool 统一绑定`public-synthetic-mock@v1`：Tool 自身 Pydantic 输入 Schema 继续作为统一输入合同，Adapter 额外声明能力、只读边界、公开输出必填字段、来源系统与证据合同版本。Tool Gateway 在调用前校验能力，在成功输出后再次验证字段合同；任一漂移返回稳定原因码，不能传给 Agent/固定图或 Pi Bridge。
- Connector 侧质量门禁新增有界重试、显式超时、公开合成故障注入、按 Connector/能力限流、熔断与半开恢复。公开合成 Mock 保持同线程执行，以避免为统一超时而破坏临时 SQLite 的线程亲和；未来网络 Connector 必须显式启用 handler 硬超时或在传输层提供等价有界合同。`benchmarks/run_connector_mock_load.py`成为总门禁的一部分：8 并发、120 次公开合成调用完成，Connector 健康状态为 closed。
- 验证（固定 test、公开合成、无外部模型/真实系统）：Connector 负例、超时注入/真实可选硬超时、重试、限流、熔断/恢复、输出 Schema 漂移与既有域快照兼容回归通过；完整`zsh scripts/run_stability_release_checks.sh`完成 **549 项通过、1 项可选集成跳过**，含 Ruff、Shell/Node/Pi 语法、差异检查、Mock Agent→Tool HTTP 烟测和 120/120 Connector 有界并发回归。
- 证据层级：P2.1 达到 L1/L2 与受控本机公开合成回归，已勾选。P2.2 仅完成 Connector 侧质量门禁；导入 UI 的映射预览、dry-run、质量报告、失败重试/取消和发布检查点仍未完成，因此 P2.2 保持未勾选。未连接真实业务系统、未调用外部模型、未读取真实业务数据，未进行 Pilot PostgreSQL、浏览器或生产容量验证。

## 2026-09-14：阶段 15 P2.2 Connector 质量门禁与导入预检闭环

- P2.2 已完成：Connector 继续只调用公开合成 Mock，覆盖输入/输出契约、输出 Schema 漂移、受控超时/不可用注入、限流、有限重试、熔断/半开恢复和 8 并发 120 次容量回归。Mock 线程边界与未来网络 Adapter 的显式硬超时要求已在合同和测试中区分。
- 新增登录与 CSRF 保护的`POST /api/v1/imports/preview`。预检只读取每个 UTF-8 CSV 的受限片段，返回字段映射计数、敏感字段/Schema 漂移质量结论和完整发布检查点说明；它不保存文件、创建批次、写入数据库或回显原始表头/行。前端要求预检通过后才解锁提交，并将此前 UI/接收层与 Worker 不一致的`.xlsx`入口收口为 CSV。
- 任务状态新增创建人范围内的失败重试与 pending 取消：重试沿用同一批次、生成新 attempt 与`MANIFEST_LOCKED`安全摘要，最多三次；取消只允许 Worker 领取前执行，写受控终态/报告且不发布候选版本。提交后的全量 Worker Schema、主键、对账、索引与原子发布门禁保持唯一发布事实。
- 验证（固定`test`、公开合成、无外部模型/真实系统）：预检正反例、Schema 漂移不回显源字段、`.xlsx`拒绝、创建人越权、重试/取消状态边界、认证/CSRF ASGI HTTP 共 40 项相关回归通过；`zsh scripts/run_stability_release_checks.sh`随后完成 **555 项通过、1 项可选集成跳过**，Ruff、Shell/Node/Pi 语法、`git diff --check`、Mock HTTP 冒烟及 120/120 Connector 并发回归均通过。浏览器 Gate 4、Pilot PostgreSQL、真实 Connector/模型/数据与生产容量仍未验证。

## 2026-09-14：阶段 15 P2.3 Agent/Skill 生命周期受控发布

- 新迁移`0027_agent_lifecycle_effective_from`为受控 Agent 候选记录计划生效时间。`agent_definition`继续是不可变版本历史：Studio 只能从既有 Agent 复制并修订显示名称与说明；服务端静态校验要求角色、业务域、Skill 绑定、Tool、模型策略、委派和只读边界与稳定版本完全一致。请求体即使夹带能力字段也不会被 Schema 接纳或写入定义，页面没有 Skill 正文或仓库可执行代码编辑入口。
- Agent 候选复用既有 G1 合成评测、G2 Tool 权限、G3 安全合同、G4 基线比较、G5 管理员 CSRF 批准、G6 10/25/50/100 会话稳定灰度和 G7 三次不健康自动回滚。候选必须指定未来生效时间；时间未到、版本锁/Skill 修订合同变化或能力漂移时，选择器继续返回稳定 Agent。100% 推广后才在同一事务原子切换 Agent 为`registered`并将旧版`superseded`，健康失败回滚会恢复旧版。
- 固定图在命中 Agent 灰度时临时装载候选控制面并在安全轨迹记录发布引用；没有候选、未命中会话或发生多候选歧义时保持稳定控制面。Skill 内容仍受版本控制和代码审查约束；其运行规则修订进入`reviewed_contract_ref`，变更后旧候选不能继续批准、扩灰度或推广。
- 验证（固定`test`、公开合成、无外部模型/真实系统）：Agent 草稿继承与越权拒绝、定时灰度、会话稳定选择、原子推广、三次健康失败自动回滚、固定图发布引用、CSRF ASGI API 与 Alembic head/回退回归通过。随后执行`zsh scripts/run_stability_release_checks.sh`、Ruff、Node 语法和`git diff --check`均成功。证据达到 L1/L2、SQLite/API 与受控本机 Mock；未执行 Pilot PostgreSQL 迁移、负责人浏览器 Gate 4、真实模型/真实 Connector/真实数据或生产流量验证。

## 2026-09-14：阶段 15 P2.4 未来写操作不可执行检查点

- 新增`app/write_operation_contract.py`及`docs/project/WRITE_OPERATION_CHECKPOINT_CONTRACT.md`。合同把未来写入的 Connector 合同、dry-run、人工批准、二次确认、幂等锁、执行检查点、补偿合同和事后审计固定为八项必经门；当前不产生可执行请求。
- 新增受 CSRF 保护的`POST /api/v1/write-operations/preview`。它只接收动作标识和客户端 UUID 幂等键，返回不可逆摘要与固定检查点，并恒为`execution_allowed=false`、`WRITE_OPERATION_DISABLED`。接口没有目标系统、业务对象或自由参数，不创建任务、不调用 Connector、不写业务数据；`/execute`路由不存在。
- 写入边界继续由两层强制：`ToolRegistry.register`拒绝任意`read_only=false` Tool，控制面拒绝`can_write=true` Agent。新增回归覆盖不可执行预览、UUID 负例、CSRF、无执行路由以及写 Tool 注册拒绝。
- 验证（固定`test`、公开合成、无外部模型/真实系统）：P2.4 合同/API、Tool Registry 与控制面 25 项单元/ASGI 回归通过；Python compileall、Ruff format/check、Node 静态检查和`git diff --check`通过。证据达到 L1/L2 与本机 ASGI HTTP；没有真实业务写入、真实 Connector、Pilot PostgreSQL、负责人浏览器或受控试运行验证，不能表述为已支持写操作。

## 2026-09-14：阶段 15 P2.5 持久安全时间序列与人工改进闭环

- 新迁移`0028_operational_observability`建立`operational_metric_point`、`operational_alert`和`operational_improvement_candidate`。它们只保存固定维度/指标/状态/安全引用；不保存问题、答案、Prompt、工具参数、业务明细、用户标识或自由文本。
- SQL Agent Run Recorder 会在保存根运行和步骤轨迹的同一事务中写入 Agent、工作流和 Tool 的运行/失败/降级/步骤/调用计数。管理员可按维度读取小时趋势，并在限定窗口评估错误预算；告警按安全哈希去重、可人工确认，并在指标恢复或发布健康通过时恢复。
- 反馈只会生成分类化的评测改进候选和风险标签，发布健康失败同样生成高风险候选。候选不能自动修改评测或发布：必须由管理员先批准，之后服务端确认当前`eval-*`快照才可标记进入基线。Mock/测试存储明确为`mock_ephemeral`；测试环境不会继承本机 PostgreSQL 地址。
- 验证（固定`test`、公开合成、无外部模型/真实系统）：安全趋势、错误预算告警的去重/恢复、反馈/发布健康候选、人工基线确认、SQL Agent Run 同事务记录、ASGI HTTP 流程、Alembic 头升级和静态检查共 13 项相关回归通过；Ruff、Node 和`git diff --check`通过。随后完整`zsh scripts/run_stability_release_checks.sh`以成功状态结束，覆盖全量单元/集成、静态检查、Mock Agent→Tool 烟测和 Connector 有界并发。证据当前为 L1/L2、SQLite/API/Mock；未执行 Pilot PostgreSQL 的`0028`迁移、L5 浏览器、真实流量/SLA、真实 Connector/模型/数据或真实告警演练。

## 2026-09-14：Pilot 迁移、重启与 PostgreSQL 轨迹验证

- 迁移前已创建并认证校验本机加密备份`backup-20260914T142518Z-7e52997cac51`；备份位于项目私有目录，未上传、未打印密钥或业务内容。
- Pilot PostgreSQL 从`0017_persistent_conversation_context`升级至`0028_operational_observability`，随后`alembic current`与`alembic heads`均返回`0028_operational_observability (head)`。升级补齐 Agent Skill 绑定、反馈/发布治理、运行轨迹元数据、生命周期与可观察性表；没有导入或修改业务事实。
- 重装当前用户的本机 Pilot Web LaunchAgent 后，`127.0.0.1:8011/api/v1/health/live`返回`ok`，`/api/v1/health/ready`返回`ready`；数据库、Redis 和 Worker 心跳均为`READY`。PostgreSQL 与 Redis 就绪探测现并行执行，实际响应约 0.2 秒，修复了旧进程串行探测在 5-8 秒健康探针内被误判超时的问题。
- 在`pilot/public_synthetic_mock`配置运行`run_pilot_postgres_trace_load.py`：6 并发完成 48 个“查询 P1001 商品信息→继续分析一下怎么卖得更好”场景，写入 96 条白名单安全 Agent 轨迹，用新 Memory 实例成功恢复商品实体、经营分析任务和实际工具集合；脚本随后清理本轮短期会话状态。未调用外部模型，未读取/写入 Pilot 业务数据，不代表浏览器、真实 Connector、真实模型、Redis/Celery 吞吐或生产容量。
- 证据层级：L1/L2 自动门禁、L3 本机 Pilot API、PostgreSQL 迁移与有界压力验证已完成。P0.7 可复现 Git 基线与 P0.8 管理员浏览器 Gate 4 仍未完成，不能据此宣称版本发布或 Web 用户流程已验收。

## 2026-09-14：公开合成库存清单 Tool 与 Pilot 注册表升级

- 故障根因：`库存还剩哪些商品？`在 Pilot Mock 环境被识别为库存查询，但旧 Tool Gateway 只支持带商品编号的`get_product`；Supervisor 因没有可解析编号拒绝委派，Pi 的宽泛回退又将真实原因显示成“受控 Agent 策略不可用”。这不是库存数据缺失或 Agent 未注册。
- 修复：新增只读`list_inventory`，固定返回最多 20 个公开合成的有库存商品及编号、名称、库存、状态、数据版本和来源；新增`INVENTORY_QUERY`路由、`product-evidence`最小权限、Connector 输出合同、Pi 工具白名单、Supervisor 摘要及独立的 Pi→Supervisor 回退回归。工具总数统一为 11；非 Mock/无库存快照场景仍保持拒答，不会把目录或 Memory 当库存事实。
- 持久化定义：新增`0029_product_inventory_tool_registration`，只升级源码受控的`product-evidence@v1`基线工具清单为`get_product`、`list_inventory`、`get_product_performance`、`get_order_snapshot`，保留其他 Agent/版本不变。它解决了代码注册表与 Pilot PostgreSQL 既有定义不一致的问题。
- 验证：相关单元/API/运行时回归 134 项通过；`0029_product_inventory_tool_registration`已实际应用到 Pilot PostgreSQL，随后只读核对`product-evidence@v1`的四项权限与`alembic current`头。完整`zsh scripts/run_stability_release_checks.sh`在迁移后再次成功（公开合成、外部模型关闭），其中 HTTP 冒烟已确认“库存还剩哪些商品？”实际调用`list_inventory`并返回 P1001 库存。8011 Pilot LaunchAgent 重装后监听 PID 与 LaunchAgent PID 一致，存活/就绪检查通过。未发起外部模型问答，也未完成负责人浏览器 Gate 4。

## 2026-09-15：阶段 15 P0.8 负责人浏览器 Gate 4 验收完成

- 负责人确认已在`http://127.0.0.1:8011/`的管理员 Pilot 浏览器会话完成：管理员登录、`查询 P1001 商品信息`→`继续分析一下怎么卖得更好`的连续追问、Studio 受控发布，以及反馈提交。
- 证据归属必须区分：这是负责人 L5 手动浏览器验收；问答事实层继续使用公开合成 Mock Tool，运行/反馈/发布持久化环境为 Pilot PostgreSQL。Codex 当时没有可接管浏览器会话，未把负责人操作改写为自动化浏览器证据，也没有将截图、问题或回答正文写入仓库。
- 同日只读存活/就绪检查返回`ok`/`ready`，数据库、Redis 与 Worker 均为`READY`；外部模型为`NOT_VERIFIED`，健康检查未发起调用。该记录不代表真实 Connector、真实业务数据、真实生产流量/SLA 或真实告警演练。

## 2026-09-15：阶段 12 DeepSeek 公开合成混合问答验证

- 经负责人明确确认，执行一次`LLM_MAX_RETRIES=0 .venv/bin/python scripts/run_deepseek_mixed_synthetic_probe.py --confirm-external-call`。它只发送固定公开合成问题、两条确定性销售额和公开 SOP 片段；结果为`deepseek-v4-flash`、`EXTERNAL_MODEL_APPROVED`、非空响应确认，输入/输出 Token 为410/307。模型正文、密钥、原始订单、个人信息、私有文件和真实业务问题均未输出或写入仓库。
- 发现并修复两个外部探针直接按文件执行时缺少项目根路径的问题；现在无确认参数会稳定返回`EXTERNAL_CALL_CONFIRMATION_REQUIRED`，不会发起网络调用。`tests.test_mixed_analysis`、`tests.test_service`、`tests.test_llm_provider`与`tests.test_settings`共52项公开合成回归通过，覆盖混合证据、受控降级、错误脱敏和配置门禁；Ruff format/check与`git diff --check`通过。
- 证据层级：一次真实外部 Provider 连通/混合组织调用，加上 L1/L2 公开合成回归与既有负责人 L5 浏览器验收。它不代表真实业务数据已获云端处理授权、真实 Connector、生产质量、费用上限或 SLA；后续真实数据外发仍需逐次书面确认。

## 2026-09-15：阶段 14 Agent Studio 域分组浏览器验收完成

- 负责人确认已在管理员浏览器会话内完成 Agent Studio 域分组验收：五个业务域“零售运营 / 财务 / 销售 CRM / 智能客服 / 数据分析”均可见，Agent 和工作流均按所属域分组展示；未见“暂时不可用”、长期加载或`cards.join`类页面错误。
- 此项是负责人 L5 手动浏览器验收。Codex 当时没有可接管的浏览器连接，仅执行了与之对应的 L1/L2 自动回归：`tests.test_web_ui.WebUiTests.test_studio_ui_exposes_domain_grouping_and_labels`、`tests.test_web_ui.WebUiTests.test_studio_page_renders_platform_agents_workflows_runs_and_publish`通过，另有`node --check app/static/app.js`与`git diff --check`通过。
- 验收范围仅为本机登录保护的 Studio 呈现与分组交互，不代表真实业务数据、真实 Connector、外部模型、生产流量、SLA 或公网部署已验证。

## 2026-09-15：五轮发布前本机验证

- 第 1 轮全量门禁：`zsh scripts/run_stability_release_checks.sh`最终完成`575`项单元/集成回归（`1`项可选跳过）、Ruff format/check、Shell/Node/Pi sidecar 语法和差异检查；Mock Supervisor→Tool HTTP 烟测验证报销快照、库存清单、商品经营分析及连续追问均实际走受控 Tool。Connector 8 并发`120/120`调用完成，p95 为`0.08ms`（本机公开合成夹具）。
- 第 2 轮安全与发布治理：认证、CSRF、最小权限、Agent/工作流草稿保护、G1-G7 评测/权限/安全/回归/人工批准/灰度/回滚、反馈闭环与授权 RAG 共`42`项回归通过；未认证、越权、旧发布入口与非法反馈分别被预期拒绝。
- 第 3 轮核心业务与故障路径：路由、短期上下文、Supervisor、固定图 DAG、Tool Gateway、证据边界、混合证据、模型降级和运行可靠性共`135`项回归通过，覆盖商品/库存/订单/五业务域、超时、有限重试、未知 Tool、策略拒绝与数据不足拒答。
- 第 4 轮导入与有界并发：导入受理/预检/任务状态/Worker 心跳、Connector 契约漂移/限流/熔断和可观察性共`55`项通过；6 并发多 Agent 场景完成`48/48`，本机临时 HTTP 8 并发`120/120`成功，p95 为`53ms`。结果只反映当前机器上的临时公开合成应用。
- 第 5 轮 Pilot：`127.0.0.1:8011`存活/就绪检查返回`ok`/`ready`，数据库、Redis 和 Worker 为`READY`；公开合成 Mock 的 PostgreSQL 轨迹负载以6并发完成48个“商品查询→经营分析”场景，写入96条白名单轨迹、进程重建后的会话承接校验成功，耗时`3.338s`。外部模型关闭，未读取或修改真实业务事实。
- 本轮先后发现并修复三项**测试基线**问题：`product-evidence`草稿断言遗漏`list_inventory`、编号选择“库存情况”的 Pi 事件夹具错误声明`get_product`、运行指标脱敏断言把随机 UUID 当业务文本匹配造成偶发误报。修复后受影响专项回归和全量门禁均通过。
- 证据范围：达到 L1/L2、临时本机 HTTP/Socket、以及 L3 本机 Pilot PostgreSQL 公开合成轨迹验证；不代表真实业务数据、真实 Connector、真实模型业务问答、Redis/Celery 吞吐、浏览器性能、多进程/公网部署、真实流量或生产 SLA 已验证。
