const CHAT_SESSION_KEY = "qa-core-chat-session-v7";
let sessionId = loadChatSessionId();
const navLinks = document.querySelectorAll("[data-view]");
const panels = document.querySelectorAll("[data-view-panel]");
const pageTitle = document.querySelector("#page-title");
const authAction = document.querySelector("#auth-action");
const titles = { question: "运营问答", catalog: "商品目录", knowledge: "知识库", import: "数据导入", tasks: "任务状态", dashboard: "系统看板", studio: "Agent Studio", feedback: "反馈" };
const answerModeLabels = { local_tool: "业务数据", authorized_rag: "授权知识库", evidence_unavailable: "数据待补充", clarify_required: "需要补充条件", mixed_local_evidence_fallback: "数据与知识", local_retrieval: "知识检索", system_info: "系统说明", pi_general_chat: "通用问答", pi_local_fallback: "本地受控降级", product_analysis: "商品经营分析" };
const intentLabels = { structured_metric: "经营指标查询", rag_document: "授权资料问答", mixed_analysis: "数据与资料分析", product_query: "商品信息查询", product_analysis: "商品经营分析", order_query: "订单查询", finance_metric: "财务指标查询", expense_query: "报销单查询", crm_metric: "商机指标查询", lead_query: "商机查询", refund_query: "退款进度查询", trend_metric: "趋势分析", clarify: "需要补充条件", unavailable: "数据待补充", system_info: "系统说明", knowledge_qa: "知识问答" };
const retrievalModeLabels = { not_applicable: "本轮未使用知识库检索", authorized_local_tfidf: "已检索授权知识库（本地）", local_retrieval: "已使用本地知识检索", local_reranked: "已使用本地检索与重排" };
const degradationLabels = { PI_RUNTIME_UNAVAILABLE: "外部模型暂时不可用，已切换到本地受控问答。", MISSING_PRODUCT_PERFORMANCE_SNAPSHOT: "当前缺少商品级经营快照，不能把目录信息当作经营结论。", MISSING_PRODUCT_SCOPE: "需要先确认要分析的商品。", MISSING_INVENTORY_SNAPSHOT: "当前没有库存快照，无法给出库存结论。" };
const dataModeLabels = { public_synthetic_demo: "公开演示", mock_public_synthetic: "Mock 公开合成", pilot_mock_public_synthetic: "Pilot 工具 Mock", pilot_published_data: "已发布数据", pilot_no_published_data: "等待发布", pilot_status_unavailable: "暂时不可用" };
const MOCK_EXPERIENCE_USER_ID = "mock-local-experience";
let signedInUserId = null;

function showView(view) {
  panels.forEach((panel) => panel.classList.toggle("is-visible", panel.dataset.viewPanel === view));
  navLinks.forEach((link) => link.classList.toggle("is-active", link.dataset.view === view));
  pageTitle.textContent = titles[view] || titles.question;
  if (view === "catalog") refreshCatalog();
  if (view === "knowledge") refreshKnowledgeVersions();
  if (view === "tasks") refreshTaskStatus();
  if (view === "dashboard") refreshDashboard();
  if (view === "studio") loadStudio();
}

function routeFromHash() { showView(location.hash.replace("#", "") || "question"); }
navLinks.forEach((link) => link.addEventListener("click", () => showView(link.dataset.view)));
document.querySelectorAll("[data-view-link]").forEach((link) => link.addEventListener("click", () => showView(link.dataset.viewLink)));
window.addEventListener("hashchange", routeFromHash);
routeFromHash();

const CHAT_STORAGE_KEY = "qa-core-chat-turns-v7";
const MAX_SAVED_TURNS = 20;
let chatTurns = loadChatTurns();
let activeChatRequest = null;

function loadChatSessionId() {
  try {
    const saved = sessionStorage.getItem(CHAT_SESSION_KEY);
    if (saved && /^web-[a-z0-9-]{8,80}$/i.test(saved)) return saved;
    const created = `web-${crypto.randomUUID()}`;
    sessionStorage.setItem(CHAT_SESSION_KEY, created);
    return created;
  } catch (_) {
    return `web-${crypto.randomUUID()}`;
  }
}

function startNewChatSession() {
  sessionId = `web-${crypto.randomUUID()}`;
  try { sessionStorage.setItem(CHAT_SESSION_KEY, sessionId); } catch (_) { /* 会话仍可在本页内继续。 */ }
}

function loadChatTurns() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(CHAT_STORAGE_KEY) || "[]");
    return Array.isArray(saved) ? saved.slice(-MAX_SAVED_TURNS) : [];
  } catch (_) {
    return [];
  }
}

function saveChatTurns() {
  try { sessionStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify(chatTurns.slice(-MAX_SAVED_TURNS))); } catch (_) { /* 浏览器禁用会话存储时仍可正常问答。 */ }
}

function welcomeMessageHtml() {
  return `<article class="message-row assistant-row welcome-row"><span class="message-avatar" aria-hidden="true">Q</span><div class="message-column"><div class="message-meta"><strong>QA Core</strong><span>运营智能助手</span></div><div class="message-bubble assistant-bubble"><p>你好。你可以查询已授权的商品、库存、订单聚合指标，以及已发布的运营规则和 SOP。</p><div class="chat-suggestions" aria-label="推荐提问"><button type="button" data-question-suggestion="P1001 商品多少钱？">查询商品价格</button><button type="button" data-question-suggestion="今天库存还剩多少？">查看库存</button><button type="button" data-question-suggestion="直播结束后如何进行运营复盘？">运营复盘</button></div></div></div></article>`;
}

function evidenceHtml(turn) {
  if (turn.status === "pending") return "<p>正在等待系统返回处理结果。</p>";
  const sources = (turn.sources || []).map((item) => `<li><strong>${escapeHtml(item.filename)}</strong><span>${escapeHtml(item.text)}</span></li>`).join("");
  const fallback = turn.routingReason ? `路由说明：${escapeHtml(turn.routingReason)}` : "本次没有返回可展示的文档来源。";
  const degradation = turn.degradedReason ? (degradationLabels[turn.degradedReason] || "当前回答使用了受控降级路径。") : "";
  const contextMerge = turn.contextMerged ? "本次已结合当前会话的实体与任务状态理解续问。" : "";
  const toolNames = Array.from(new Set(turn.toolNames || [])).filter((name) => typeof name === "string" && name);
  const intentHtml = turn.intent ? `<p class="intent-trace">系统识别：${escapeHtml(intentLabels[turn.intent] || "受控处理")}</p>` : "";
  const sessionContext = sessionContextSummary(turn.sessionContext);
  const sessionContextHtml = sessionContext ? `<p class="context-state">会话承接：${escapeHtml(sessionContext)}</p>` : "";
  const sourceHtml = sources ? `<ul>${sources}</ul>` : `<p>${fallback}</p>`;
  const degradationHtml = degradation ? `<p class="degradation-note">${escapeHtml(degradation)}</p>` : "";
  const contextMergeHtml = contextMerge ? `<p class="context-merge-note">${escapeHtml(contextMerge)}</p>` : "";
  const toolTraceHtml = toolNames.length ? `<p class="tool-trace">本轮实际调用：${toolNames.map(escapeHtml).join("、")}</p>` : "";
  const retrievalLabel = retrievalModeLabels[turn.retrievalMode] || "本轮未返回检索状态";
  return `${intentHtml}${sourceHtml}${toolTraceHtml}${contextMergeHtml}${sessionContextHtml}${degradationHtml}<p class="retrieval-mode">检索状态：${escapeHtml(retrievalLabel)}</p>`;
}

function sessionContextSummary(context) {
  if (!context || typeof context !== "object") return "";
  const parts = [];
  if (context.entity_id) parts.push(`当前对象 ${context.entity_id}`);
  if (context.active_intent) parts.push(`当前任务 ${intentLabels[context.active_intent] || "受控处理"}`);
  if (Array.isArray(context.tool_names) && context.tool_names.length) parts.push(`最近工具 ${context.tool_names.join("、")}`);
  return parts.join(" · ");
}

function turnHtml(turn) {
  const isPending = turn.status === "pending";
  const isRetryable = turn.status === "error" || turn.status === "cancelled";
  const modeLabel = isPending ? "处理中" : turn.status === "cancelled" ? "已停止" : turn.status === "error" ? "需要处理" : (answerModeLabels[turn.answerMode] || "系统处理");
  const assistantText = isPending
    ? `<span class="typing-dots" aria-label="正在处理"><i></i><i></i><i></i></span><span class="stream-status">${escapeHtml(turn.streamingStatus || "正在等待服务确认…")}</span>`
    : escapeHtml(turn.answer || "暂时没有返回内容。");
  const feedbackHtml = isPending || isRetryable ? "" : turn.feedbackSubmitted ? '<div class="inline-feedback"><span>反馈已提交并进入处理队列。</span></div>' : `<div class="inline-feedback"><span>这条回答是否有帮助？</span><button class="outline-button feedback-vote" type="button" data-turn-id="${escapeHtml(turn.id)}" data-vote="helpful">有帮助</button><button class="outline-button feedback-vote" type="button" data-turn-id="${escapeHtml(turn.id)}" data-vote="needs_improvement">需改进</button></div>`;
  const retryHtml = isRetryable ? `<div class="inline-feedback"><span>${turn.status === "cancelled" ? "可重新发送本条问题。" : "可以重试本条问题。"}</span><button class="outline-button retry-turn" type="button" data-turn-id="${escapeHtml(turn.id)}">重试</button></div>` : "";
  const isFailure = turn.status === "error" || turn.status === "cancelled";
  const title = turn.status === "error" ? "暂时无法完成问答" : turn.status === "cancelled" ? "本轮已停止" : "系统回答";
  return `<article class="message-row user-row"><div class="message-column"><div class="message-meta"><strong>我</strong><span>${escapeHtml(turn.time)}</span></div><div class="message-bubble user-bubble"><p>${escapeHtml(turn.question)}</p></div></div><span class="message-avatar user-avatar" aria-hidden="true">我</span></article><article class="message-row assistant-row"><span class="message-avatar" aria-hidden="true">Q</span><div class="message-column"><div class="message-meta"><strong>QA Core</strong><span>${escapeHtml(turn.time)}</span></div><div class="message-bubble assistant-bubble ${isFailure ? "is-error" : ""}"><div class="answer-heading"><strong>${title}</strong><span class="tag">${escapeHtml(modeLabel)}</span></div><p class="answer-text">${assistantText}</p><details class="evidence-details" ${isPending ? "" : "open"}><summary>来源与处理口径</summary><div class="evidence">${evidenceHtml(turn)}</div></details>${retryHtml}${feedbackHtml}</div></div></article>`;
}

function bindSuggestionButtons() {
  document.querySelectorAll("[data-question-suggestion]").forEach((button) => button.addEventListener("click", () => {
    const input = document.querySelector("#question-input");
    input.value = button.dataset.questionSuggestion || "";
    document.querySelector("#question-count").textContent = String(input.value.length);
    input.focus();
  }));
}

function renderChatHistory({ scroll = false } = {}) {
  const history = document.querySelector("#chat-history");
  history.innerHTML = `${welcomeMessageHtml()}${chatTurns.map(turnHtml).join("")}`;
  bindSuggestionButtons();
  const latestContext = [...chatTurns].reverse().find((turn) => turn.status === "complete" && turn.sessionContext)?.sessionContext;
  const contextSummary = sessionContextSummary(latestContext);
  document.querySelector("#session-context-status").textContent = contextSummary
    ? `会话承接：${contextSummary}`
    : "短期上下文：当前会话内生效";
  if (scroll) requestAnimationFrame(() => { history.scrollTop = history.scrollHeight; });
}

function setChatRequestState(active) {
  const input = document.querySelector("#question-input");
  const send = document.querySelector("#ask-question");
  const stop = document.querySelector("#stop-question");
  const clear = document.querySelector("#clear-memory");
  input.disabled = active;
  send.disabled = active;
  clear.disabled = active;
  stop.hidden = !active;
}

async function readChatEventStream(response, onEvent) {
  if (!response.body) throw new Error("浏览器不支持流式响应，请刷新页面后重试。");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let completed = null;
  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    const frames = buffer.split("\n\n");
    buffer = frames.pop() || "";
    for (const frame of frames) {
      const event = (frame.match(/^event:\s*(.+)$/m) || [])[1] || "message";
      const raw = (frame.match(/^data:\s*(.+)$/m) || [])[1] || "{}";
      let payload;
      try { payload = JSON.parse(raw); } catch (_) { throw new Error("服务返回了无效的流式响应。"); }
      onEvent(event, payload);
      if (event === "complete") completed = payload;
      if (event === "cancelled") return { cancelled: true };
      if (event === "error") throw new Error(payload.detail || "问答服务暂时不可用。");
    }
    if (done) break;
  }
  if (!completed) throw new Error("服务未返回完整结果，请重试。");
  return { completed };
}

function applyChatResponse(turn, body, question) {
  Object.assign(turn, { status: "complete", answer: body.answer, answerMode: body.answer_mode, sources: body.sources || [], toolNames: body.tool_names || (body.tool_name ? [body.tool_name] : []), routingReason: body.routing_reason || "", retrievalMode: body.retrieval_mode || "", degradedReason: body.degraded_reason || "", intent: body.intent || "", sessionContext: body.session_context || null, executionId: body.execution_id || null, agentRunId: body.agent_run_id || null, contextMerged: Boolean(body.resolved_question && body.resolved_question !== question), streamingStatus: "" });
}

async function askQuestion({ retryQuestion = "" } = {}) {
  const input = document.querySelector("#question-input");
  const question = retryQuestion || input.value.trim();
  if (!question) { input.focus(); return; }
  if (activeChatRequest) return;
  if (!signedInUserId) {
    document.querySelector("#login-result").textContent = "请先登录管理员账号，再继续问答。";
    if (!loginDialog.open) loginDialog.showModal();
    return;
  }
  const turn = { id: crypto.randomUUID(), question, time: new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false }), status: "pending", answer: "", answerMode: "", sources: [], toolNames: [], routingReason: "", retrievalMode: "", degradedReason: "", intent: "", sessionContext: null, contextMerged: false, executionId: null, agentRunId: null, feedbackSubmitted: false, streamingStatus: "正在连接受控问答服务…" };
  const controller = new AbortController();
  activeChatRequest = { turnId: turn.id, turn, controller, cancelled: false };
  chatTurns.push(turn);
  input.value = "";
  document.querySelector("#question-count").textContent = "0";
  saveChatTurns();
  renderChatHistory({ scroll: true });
  setChatRequestState(true);
  try {
    const response = await fetch("/api/v1/chat/stream", { method: "POST", headers: { "Content-Type": "application/json" }, signal: controller.signal, body: JSON.stringify({ question, session_id: sessionId, client_turn_id: turn.id }) });
    if (!response.ok) {
      handleAuthenticationRequired(response);
      const body = await response.json().catch(() => ({}));
      throw new Error(apiErrorMessage(response, body, "问答接口暂时不可用。"));
    }
    const terminal = await readChatEventStream(response, (event, payload) => {
      if (event === "accepted") {
        turn.streamingStatus = payload.message || "正在识别意图并准备受控工具。";
        renderChatHistory({ scroll: true });
      }
    });
    if (terminal.cancelled || activeChatRequest?.cancelled) {
      Object.assign(turn, { status: "cancelled", answer: "已停止等待本轮结果；未启动的步骤和后续重试已取消。", answerMode: "cancelled", sources: [], routingReason: "本轮由用户停止；固定图会阻止后续节点和重试。", retrievalMode: "not_applicable", degradedReason: "", streamingStatus: "" });
    } else {
      applyChatResponse(turn, terminal.completed, question);
    }
  } catch (error) {
    if (activeChatRequest?.cancelled || error.name === "AbortError") {
      Object.assign(turn, { status: "cancelled", answer: "已停止等待本轮结果；未启动的步骤和后续重试已取消。", answerMode: "cancelled", sources: [], routingReason: "本轮由用户停止；固定图会阻止后续节点和重试。", retrievalMode: "not_applicable", degradedReason: "", streamingStatus: "" });
    } else {
      Object.assign(turn, { status: "error", answer: error.message, answerMode: "error", sources: [], routingReason: "服务未能提供受控回答，请联系管理员并附上请求编号。", retrievalMode: "not_applicable", degradedReason: "", streamingStatus: "" });
    }
  } finally {
    if (activeChatRequest?.turnId === turn.id) activeChatRequest = null;
    setChatRequestState(false);
  }
  saveChatTurns();
  renderChatHistory({ scroll: true });
}

function escapeHtml(value) { const node = document.createElement("span"); node.textContent = String(value); return node.innerHTML; }
function apiErrorMessage(response, body, fallback) {
  const detail = typeof body?.detail === "string" ? body.detail : fallback;
  const requestId = body?.request_id || response.headers.get("X-Request-ID");
  return requestId ? `${detail}（请求编号：${requestId}）` : detail;
}
document.querySelector("#ask-question").addEventListener("click", askQuestion);
document.querySelector("#stop-question").addEventListener("click", async () => {
  const active = activeChatRequest;
  if (!active) return;
  active.cancelled = true;
  active.controller.abort();
  try {
    const headers = {};
    const token = csrfToken();
    if (token) headers["X-CSRF-Token"] = token;
    await fetch(`/api/v1/chat/streams/${encodeURIComponent(active.turnId)}/cancel`, { method: "POST", headers });
  } catch (_) {
    // 取消是幂等的：网络已断开时，浏览器仍会停止等待；服务端会按自身预算收尾。
  }
});
document.querySelector("#question-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    askQuestion();
  }
});
document.querySelector("#question-input").addEventListener("input", (event) => { document.querySelector("#question-count").textContent = String(event.target.value.length); });
document.querySelector("#clear-memory").addEventListener("click", async () => {
  try {
    const headers = signedInUserId ? { "X-CSRF-Token": csrfToken() } : {};
    const response = await fetch(`/api/v1/chat/sessions/${encodeURIComponent(sessionId)}/memory`, { method: "DELETE", headers });
    const body = await response.json();
    if (!response.ok) {
      handleAuthenticationRequired(response);
      throw new Error(apiErrorMessage(response, body, "无法清除本次上下文。"));
    }
    chatTurns = [];
    startNewChatSession();
    saveChatTurns();
    renderChatHistory();
  } catch (error) {
    if (signedInUserId) window.alert(error.message);
  }
});
renderChatHistory();

function renderCatalogProduct(product) {
  return `<article class="catalog-item"><strong>${escapeHtml(product.product_id)}</strong><h3>${escapeHtml(product.name)}</h3><dl><div><dt>价格</dt><dd>${escapeHtml(Number(product.price).toFixed(2))}</dd></div><div><dt>库存</dt><dd>${escapeHtml(product.stock)}</dd></div><div><dt>状态</dt><dd>${escapeHtml(product.status)}</dd></div></dl></article>`;
}

async function refreshCatalog() {
  const input = document.querySelector("#catalog-query");
  const summary = document.querySelector("#catalog-summary");
  const results = document.querySelector("#catalog-results");
  if (!signedInUserId) {
    summary.textContent = "请先登录管理员账号，再查看商品目录。";
    results.innerHTML = "";
    return;
  }
  const keyword = input.value.trim();
  summary.textContent = "正在查询商品目录…";
  results.innerHTML = "";
  try {
    const response = await fetch(`/api/v1/products?keyword=${encodeURIComponent(keyword)}`);
    const body = await response.json();
    if (!response.ok) {
      handleAuthenticationRequired(response);
      throw new Error(apiErrorMessage(response, body, "商品目录暂时不可用。"));
    }
    summary.textContent = keyword ? `找到 ${body.length} 个匹配商品。` : `当前目录共 ${body.length} 个商品。`;
    results.innerHTML = body.length ? body.map(renderCatalogProduct).join("") : "<p class=\"helper-text\">没有找到匹配商品，请更换编号或名称。</p>";
  } catch (error) {
    summary.textContent = error.message;
    results.innerHTML = "";
  }
}

document.querySelector("#search-catalog").addEventListener("click", refreshCatalog);
document.querySelector("#catalog-query").addEventListener("keydown", (event) => { if (event.key === "Enter") { event.preventDefault(); refreshCatalog(); } });

async function refreshReadiness() {
  const panel = document.querySelector("#readiness-panel");
  panel.className = "task-status"; panel.innerHTML = "<span class=\"status-dot\"></span><span>正在检查服务状态…</span>";
  try {
    const response = await fetch("/api/v1/health/ready"); const body = await response.json();
    if (!response.ok) throw new Error("健康检查暂时不可用。");
    const component = body.components?.[0]; const isReady = body.status === "ready";
    panel.classList.toggle("is-warning", !isReady); panel.innerHTML = `<span class="status-dot"></span><span>${isReady ? "服务已就绪" : "服务尚未就绪"}：${escapeHtml(component?.reason || "未提供原因")}</span>`;
    document.querySelector("#degrade-status").textContent = isReady ? "运行正常" : "未就绪";
  } catch (error) { panel.classList.add("is-error"); panel.innerHTML = `<span class="status-dot"></span><span>${escapeHtml(error.message)}</span>`; document.querySelector("#degrade-status").textContent = "无法检查"; }
}

function formatTime(value) {
  if (!value) return "尚未完成";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "时间不可用" : parsed.toLocaleString("zh-CN", { hour12: false });
}

function renderTask(task) {
  const latest = task.latest_completed_step?.label || "尚未完成步骤";
  const failure = task.failure_message ? `<div class="task-failure"><p><strong>失败环节：</strong>${escapeHtml(task.failed_step || "处理过程")}</p><p>${escapeHtml(task.failure_message)}</p><p><strong>建议：</strong>${escapeHtml(task.recommended_action || "请通过受控流程重新提交。")}</p></div>` : "";
  const actions = `${task.can_retry ? `<button class="outline-button import-task-action" type="button" data-import-action="retry" data-task-id="${escapeHtml(task.task_id)}">重试</button>` : ""}${task.can_cancel ? `<button class="outline-button import-task-action" type="button" data-import-action="cancel" data-task-id="${escapeHtml(task.task_id)}">取消</button>` : ""}`;
  return `<article class="task-card"><h3>${escapeHtml(task.state_label)}</h3><p class="task-meta">任务 ${escapeHtml(task.task_id)} · 第 ${escapeHtml(task.attempt_no)} 次尝试</p><dl><div><dt>完成进度</dt><dd>${escapeHtml(task.completed_step_count)}/${escapeHtml(task.total_step_count)}</dd></div><div><dt>最近完成步骤</dt><dd>${escapeHtml(latest)}</dd></div><div><dt>完成时间</dt><dd>${escapeHtml(formatTime(task.finished_at))}</dd></div><div><dt>状态更新时间</dt><dd>${escapeHtml(formatTime(task.state_changed_at))}</dd></div></dl>${failure}${actions ? `<div class="form-actions">${actions}</div>` : ""}</article>`;
}

async function refreshTaskStatus() {
  const panel = document.querySelector("#readiness-panel");
  const list = document.querySelector("#task-list");
  panel.className = "task-status";
  panel.innerHTML = "<span class=\"status-dot\"></span><span>正在读取任务状态…</span>";
  list.innerHTML = "";
  try {
    const response = await fetch("/api/v1/imports/tasks?limit=20");
    const body = await response.json();
    if (!response.ok) {
      handleAuthenticationRequired(response);
      throw new Error(apiErrorMessage(response, body, "任务状态暂时不可用。"));
    }
    panel.innerHTML = "<span class=\"status-dot\"></span><span>已更新本人导入任务状态。</span>";
    list.innerHTML = body.length ? body.map(renderTask).join("") : "<p class=\"helper-text\">当前没有可显示的导入任务。</p>";
  } catch (error) {
    panel.classList.add("is-warning");
    panel.innerHTML = `<span class="status-dot"></span><span>${escapeHtml(error.message)}</span>`;
    list.innerHTML = "<p class=\"helper-text\">完成登录与导入配置后，可在这里查看任务进度。</p>";
  }
}
async function refreshSystemStatus() {
  const dataMode = document.querySelector("#data-mode");
  const dataDate = document.querySelector("#data-date");
  const dataBatch = document.querySelector("#data-batch");
  const degradeStatus = document.querySelector("#degrade-status");
  const degradeReason = document.querySelector("#degrade-reason");
  try {
    const response = await fetch("/api/v1/system/status");
    const body = await response.json();
    if (!response.ok) throw new Error("系统状态暂时不可用。");
    dataMode.textContent = dataModeLabels[body.data_mode] || body.data_mode;
    dataDate.textContent = body.data_date || "暂无可用数据日期";
    dataBatch.textContent = body.data_batch || "尚无导入批次";
    degradeStatus.textContent = body.degraded ? "已降级" : "正常";
    degradeReason.textContent = body.degradation_reason;
  } catch (error) {
    dataMode.textContent = "状态不可用"; dataDate.textContent = "无法检查"; dataBatch.textContent = "无法检查";
    degradeStatus.textContent = "无法检查"; degradeReason.textContent = error.message;
  }
}
document.querySelector("#refresh-readiness").addEventListener("click", refreshTaskStatus); refreshReadiness(); refreshSystemStatus();
document.querySelector("#task-list").addEventListener("click", async (event) => {
  const button = event.target.closest(".import-task-action");
  if (!button) return;
  const action = button.dataset.importAction;
  const taskId = button.dataset.taskId;
  button.disabled = true;
  try {
    const response = await fetch(`/api/v1/imports/tasks/${encodeURIComponent(taskId)}/${action}`, { method: "POST", headers: { "X-CSRF-Token": csrfToken() } });
    const body = await response.json();
    if (!response.ok) throw new Error(apiErrorMessage(response, body, "任务操作暂时不可用。"));
    await refreshTaskStatus();
  } catch (error) { button.disabled = false; alert(error.message); }
});

function selectedImportFiles() {
  return [
    [document.querySelector("#import-product-file").files[0], "PRODUCT_MASTER"],
    [document.querySelector("#import-order-file").files[0], "ORDER_DETAIL"],
  ];
}

function resetImportPreview() {
  const button = document.querySelector("#submit-import");
  button.disabled = true;
  button.textContent = "预检后提交并开始处理";
  document.querySelector("#import-preview-report").innerHTML = "";
}

function renderImportPreview(body) {
  const files = body.file_results.map((file) => `<article class="task-card"><h3>${escapeHtml(file.entity_kind)} · ${escapeHtml(file.preview_state)}</h3><dl><div><dt>字段映射</dt><dd>${escapeHtml(file.present_expected_field_count)}/${escapeHtml(file.expected_field_count)}</dd></div><div><dt>缺失字段数</dt><dd>${escapeHtml(file.missing_field_count)}</dd></div><div><dt>额外字段数</dt><dd>${escapeHtml(file.unexpected_field_count)}</dd></div><div><dt>抽样数据行</dt><dd>${escapeHtml(file.sampled_row_count)}${file.content_truncated ? "（片段已截断）" : ""}</dd></div></dl></article>`).join("");
  const checks = body.quality_checks.map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  return `<article class="task-card"><h3>${body.valid ? "预检通过" : "预检未通过"}</h3><p>dry-run：未保存文件、未创建批次、未发布数据版本。</p><ul>${checks}</ul><p class="helper-text">${escapeHtml(body.publish_checkpoint)}</p></article>${files}`;
}

async function previewImport() {
  const result = document.querySelector("#import-result");
  const report = document.querySelector("#import-preview-report");
  const files = selectedImportFiles();
  if (files.some(([file]) => !file)) { result.textContent = "请同时选择商品主表和订单明细 CSV 文件。"; return; }
  if (!signedInUserId) { result.textContent = "请先登录管理员账号，再进行导入预检。"; loginDialog.showModal(); return; }
  const formData = new FormData();
  files.forEach(([file, entityKind]) => { formData.append("files", file); formData.append("entity_kinds", entityKind); });
  formData.append("schema_version", document.querySelector("#import-schema-version").value.trim());
  result.textContent = "正在预检字段映射与质量；文件不会被保存。";
  try {
    const response = await fetch("/api/v1/imports/preview", { method: "POST", headers: { "X-CSRF-Token": csrfToken() }, body: formData });
    const body = await response.json();
    if (!response.ok) { handleAuthenticationRequired(response); throw new Error(apiErrorMessage(response, body, "导入预检暂时不可用。")); }
    report.innerHTML = renderImportPreview(body);
    const submit = document.querySelector("#submit-import");
    submit.disabled = !body.valid;
    submit.textContent = body.valid ? "提交并开始处理" : "请修正预检问题后再提交";
    result.className = `form-result${body.valid ? " is-success" : ""}`;
    result.textContent = body.valid ? "预检通过；提交后仍会执行完整 Worker 校验与发布门禁。" : "预检发现字段或安全问题，尚未提交任何数据。";
  } catch (error) { resetImportPreview(); result.textContent = error.message; }
}
document.querySelector("#preview-import").addEventListener("click", previewImport);
["#import-product-file", "#import-order-file", "#import-schema-version"].forEach((selector) => document.querySelector(selector).addEventListener("change", resetImportPreview));

async function submitImport(event) {
  event.preventDefault();
  const result = document.querySelector("#import-result");
  result.className = "form-result";
  if (!signedInUserId) {
    result.textContent = "请先登录管理员账号，再提交受控导入。";
    loginDialog.showModal();
    return;
  }
  const [productFile] = selectedImportFiles()[0];
  const [orderFile] = selectedImportFiles()[1];
  if (!productFile || !orderFile) {
    result.textContent = "请同时选择商品主表和订单明细文件。";
    return;
  }
  const batchType = document.querySelector("#import-batch-type").value;
  const dateStart = document.querySelector("#import-date-start").value;
  const dateEnd = document.querySelector("#import-date-end").value;
  if (batchType === "DAILY_PARTITION_SNAPSHOT" && (!dateStart || dateStart !== dateEnd)) {
    result.textContent = "每日完整快照需要填写同一个业务日期。";
    return;
  }
  const formData = new FormData();
  [
    [productFile, "PRODUCT_MASTER"],
    [orderFile, "ORDER_DETAIL"],
  ].forEach(([file, entityKind]) => {
    if (file) { formData.append("files", file); formData.append("entity_kinds", entityKind); }
  });
  const importFields = {
    batch_type: "#import-batch-type",
    source_system: "#import-source-system",
    source_export_id: "#import-source-export-id",
    schema_version: "#import-schema-version",
    authorization_scope_ref: "#import-authorization-scope",
    business_date_start: "#import-date-start",
    business_date_end: "#import-date-end",
  };
  Object.entries(importFields).forEach(([name, selector]) => {
    const value = document.querySelector(selector).value.trim();
    if (value) formData.append(name, value);
  });
  if (batchType === "DAILY_PARTITION_SNAPSHOT") {
    formData.append("complete_snapshot", "true");
  }
  result.textContent = "正在受控提交；文件内容不会显示在页面或日志中。";
  try {
    const response = await fetch("/api/v1/imports", { method: "POST", headers: { "X-CSRF-Token": csrfToken() }, body: formData });
    const body = await response.json();
    if (!response.ok) {
      handleAuthenticationRequired(response);
      throw new Error(apiErrorMessage(response, body, "导入提交暂时不可用。"));
    }
    result.classList.add("is-success");
    result.textContent = body.reused ? "已识别为同一批次，无需重复提交。" : "已提交。请在任务状态页等待处理完成。";
    location.hash = "tasks";
    showView("tasks");
  } catch (error) { result.textContent = error.message; }
}
document.querySelector("#import-form").addEventListener("submit", submitImport);

const MAX_KNOWLEDGE_FILE_BYTES = 200000;

function knowledgeDocumentElements() {
  return Array.from(document.querySelectorAll("[data-knowledge-document]"));
}

function refreshKnowledgeDocumentLegends() {
  knowledgeDocumentElements().forEach((item, index) => { item.querySelector("legend").textContent = `资料 ${index + 1}`; });
}

function addKnowledgeDocument() {
  const container = document.querySelector("#knowledge-documents");
  const source = knowledgeDocumentElements()[0];
  const documentItem = source.cloneNode(true);
  documentItem.querySelectorAll("input, textarea").forEach((field) => { field.value = ""; });
  documentItem.querySelector("[data-knowledge-document-kind]").value = "POLICY";
  container.append(documentItem);
  refreshKnowledgeDocumentLegends();
  documentItem.querySelector("[data-knowledge-source-name]").focus();
}

async function loadKnowledgeFile(input) {
  const result = document.querySelector("#knowledge-result");
  const file = input.files?.[0];
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".txt")) {
    input.value = "";
    result.textContent = "资料文件仅支持 .txt 格式。";
    return;
  }
  if (file.size > MAX_KNOWLEDGE_FILE_BYTES) {
    input.value = "";
    result.textContent = "资料文件超过 200,000 字节，请拆分后再发布。";
    return;
  }
  try {
    const text = await file.text();
    if (!text.trim()) throw new Error("资料文件为空，请选择包含内容的文件。");
    const documentItem = input.closest("[data-knowledge-document]");
    documentItem.querySelector("[data-knowledge-text]").value = text;
    result.className = "form-result is-success";
    result.textContent = "资料内容已载入，请确认资料名称、类型和授权登记编号。";
  } catch (error) {
    input.value = "";
    result.className = "form-result";
    result.textContent = error.message || "无法读取资料文件。";
  }
}

document.querySelector("#add-knowledge-document").addEventListener("click", addKnowledgeDocument);
document.querySelector("#knowledge-documents").addEventListener("click", (event) => {
  const button = event.target.closest("[data-remove-knowledge-document]");
  if (!button) return;
  const documents = knowledgeDocumentElements();
  if (documents.length === 1) {
    document.querySelector("#knowledge-result").textContent = "知识库版本至少需要保留一份资料。";
    return;
  }
  button.closest("[data-knowledge-document]").remove();
  refreshKnowledgeDocumentLegends();
});
document.querySelector("#knowledge-documents").addEventListener("change", (event) => {
  if (event.target.matches("[data-knowledge-file]")) loadKnowledgeFile(event.target);
});

async function publishKnowledge(event) {
  event.preventDefault();
  const result = document.querySelector("#knowledge-result");
  result.className = "form-result";
  if (!signedInUserId) {
    result.textContent = "请先登录管理员账号，再发布知识库。";
    loginDialog.showModal();
    return;
  }
  const payload = {
    version_key: document.querySelector("#knowledge-version-key").value.trim(),
    documents: knowledgeDocumentElements().map((item) => ({
      source_name: item.querySelector("[data-knowledge-source-name]").value.trim(),
      document_kind: item.querySelector("[data-knowledge-document-kind]").value,
      authorization_scope_ref: item.querySelector("[data-knowledge-authorization]").value.trim(),
      text: item.querySelector("[data-knowledge-text]").value.trim(),
    })),
  };
  const hasIncompleteDocument = payload.documents.some((item) => !item.source_name || !item.authorization_scope_ref || !item.text);
  const sourceNames = payload.documents.map((item) => item.source_name);
  if (!payload.version_key || hasIncompleteDocument) {
    result.textContent = "请完整填写版本、资料名称、授权登记编号和资料内容。";
    return;
  }
  if (new Set(sourceNames).size !== sourceNames.length) {
    result.textContent = "同一版本内的资料名称不能重复。";
    return;
  }
  result.textContent = "正在发布知识库版本…";
  try {
    const response = await fetch("/api/v1/knowledge-bases", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken() },
      body: JSON.stringify(payload),
    });
    const body = await response.json();
    if (!response.ok) {
      handleAuthenticationRequired(response);
      throw new Error(apiErrorMessage(response, body, "知识库发布暂时不可用。"));
    }
    result.classList.add("is-success");
    result.textContent = `已发布 ${body.version_key}，包含 ${body.document_count} 份资料。`;
    knowledgeDocumentElements().forEach((item) => {
      item.querySelector("[data-knowledge-text]").value = "";
      item.querySelector("[data-knowledge-file]").value = "";
    });
    refreshKnowledgeVersions();
  } catch (error) { result.textContent = error.message; }
}
document.querySelector("#knowledge-form").addEventListener("submit", publishKnowledge);

function renderKnowledgeVersion(version) {
  const state = version.visibility_state === "published" && !version.retired_at ? "当前使用中" : "历史版本";
  const documents = (version.documents || []).map((document) => `<li><strong>${escapeHtml(document.source_name)}</strong> · ${escapeHtml(document.document_kind)} · 授权：${escapeHtml(document.authorization_scope_ref)}</li>`).join("");
  return `<article class="catalog-item"><strong>${escapeHtml(state)}</strong><h3>${escapeHtml(version.version_key)}</h3><dl><div><dt>发布时间</dt><dd>${escapeHtml(formatTime(version.published_at))}</dd></div><div><dt>资料数量</dt><dd>${escapeHtml(version.documents?.length || 0)}</dd></div></dl>${documents ? `<ul>${documents}</ul>` : ""}</article>`;
}

async function refreshKnowledgeVersions() {
  const summary = document.querySelector("#knowledge-versions-summary");
  const list = document.querySelector("#knowledge-version-list");
  if (!signedInUserId) {
    summary.textContent = "请先登录管理员账号，再查看知识库版本。";
    list.innerHTML = "";
    return;
  }
  summary.textContent = "正在读取版本记录…";
  list.innerHTML = "";
  try {
    const response = await fetch("/api/v1/knowledge-bases?limit=20");
    const body = await response.json();
    if (!response.ok) {
      handleAuthenticationRequired(response);
      throw new Error(apiErrorMessage(response, body, "知识库版本暂时不可用。"));
    }
    summary.textContent = body.length ? `已读取 ${body.length} 个知识库版本。` : "当前还没有可显示的知识库版本。";
    list.innerHTML = body.map(renderKnowledgeVersion).join("");
  } catch (error) {
    summary.textContent = error.message;
    list.innerHTML = "";
  }
}
document.querySelector("#refresh-knowledge-versions").addEventListener("click", refreshKnowledgeVersions);

function metricText(selector, value) { document.querySelector(selector).textContent = value; }
function displayNumber(value) { return Number.isFinite(value) ? new Intl.NumberFormat("zh-CN").format(value) : "—"; }
function displayRate(value) { return Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : "—"; }
function displaySeconds(value) {
  if (!Number.isFinite(value)) return "—";
  if (value < 60) return `${value} 秒`;
  if (value < 3600) return `${Math.floor(value / 60)} 分 ${value % 60} 秒`;
  return `${Math.floor(value / 3600)} 小时 ${Math.floor((value % 3600) / 60)} 分`;
}
function dashboardError(response, body, fallback) { return apiErrorMessage(response, body, fallback); }
async function fetchDashboardMetric(path, fallback) {
  const response = await fetch(path);
  const body = await response.json();
  if (!response.ok) throw new Error(dashboardError(response, body, fallback));
  return body;
}
function setServiceDashboard(ready, api) {
  const isReady = ready.status === "ready";
  metricText("#service-readiness", isReady ? "已就绪" : "未就绪");
  metricText("#service-readiness-detail", ready.components?.[0]?.reason || "未提供原因");
  metricText("#service-dashboard-status", isReady ? "服务可响应" : "需要关注");
  metricText("#service-api-total", displayNumber(api.total_requests));
  metricText("#service-api-error-rate", displayRate(api.server_error_rate));
  metricText("#service-api-error-detail", `5xx：${displayNumber(api.server_error_requests)} / ${displayNumber(api.total_requests)} 次 API 请求`);
  metricText("#service-api-p95", api.latency?.p95_upper_bound_ms == null ? "暂无样本" : `≤ ${displayNumber(api.latency.p95_upper_bound_ms)} ms`);
  return api.window_started_at;
}
function setImportDashboard(snapshot) {
  metricText("#import-dashboard-status", "已读取");
  metricText("#import-success-rate", displayRate(snapshot.success_rate));
  metricText("#import-success-detail", `终态：${displayNumber(snapshot.completed_task_count)} 完成 / ${displayNumber(snapshot.terminal_task_count)} 次尝试`);
  metricText("#import-queue-depth", displayNumber(snapshot.queue_depth));
  metricText("#import-oldest-pending", snapshot.oldest_pending_seconds == null ? "暂无等待" : displaySeconds(snapshot.oldest_pending_seconds));
  metricText("#import-active-count", displayNumber(snapshot.active_task_count));
  metricText("#import-dashboard-note", "pending 只是数据库等待队列代理；本页不展示 Redis broker 深度、任务 ID、文件或业务数据。");
}
function setImportDashboardUnavailable(message) {
  metricText("#import-dashboard-status", "未配置");
  ["#import-success-rate", "#import-queue-depth", "#import-oldest-pending", "#import-active-count"].forEach((selector) => metricText(selector, "—"));
  metricText("#import-success-detail", "无导入任务数据库，无法生成汇总");
  metricText("#import-dashboard-note", message);
}
function setAiDashboard(snapshot) {
  metricText("#ai-dashboard-status", "已读取");
  metricText("#ai-query-count", displayNumber(snapshot.query_count));
  metricText("#ai-degraded-detail", `降级：${displayNumber(snapshot.degraded_response_count)} 次（${displayRate(snapshot.degraded_response_rate)}）`);
  metricText("#ai-rag-no-result", `${displayNumber(snapshot.rag_no_result_count)} 次`);
  metricText("#ai-model-failures", `${displayNumber(snapshot.model_failure_count)} 次`);
  metricText("#ai-model-detail", `未配置：${displayNumber(snapshot.model_not_configured_count)} 次；各类失败均已分开聚合`);
  metricText("#ai-token-count", `${displayNumber(snapshot.model_prompt_tokens)} / ${displayNumber(snapshot.model_completion_tokens)}`);
  metricText("#ai-token-detail", `输入 / 输出 Token；有报告 ${displayNumber(snapshot.model_usage_reported_count)} 次，未报告 ${displayNumber(snapshot.model_usage_unreported_count)} 次`);
  const cacheAccesses = snapshot.cache_hits + snapshot.cache_misses;
  metricText("#ai-cache-hit-rate", cacheAccesses ? displayRate(snapshot.cache_hit_rate) : "暂无访问");
  metricText("#ai-cache-detail", `命中 ${displayNumber(snapshot.cache_hits)} 次，未命中 ${displayNumber(snapshot.cache_misses)} 次；仅 EmbeddingCache`);
}
function setAiDashboardUnavailable(message) {
  metricText("#ai-dashboard-status", "暂时不可用");
  ["#ai-query-count", "#ai-rag-no-result", "#ai-model-failures", "#ai-token-count", "#ai-cache-hit-rate"].forEach((selector) => metricText(selector, "—"));
  metricText("#ai-dashboard-note", message);
}
async function refreshDashboard() {
  const windowLabel = document.querySelector("#dashboard-window");
  windowLabel.textContent = "正在读取安全聚合…";
  const [readyResult, apiResult, importResult, aiResult] = await Promise.allSettled([
    fetchDashboardMetric("/api/v1/health/ready", "健康状态暂时不可用。"),
    fetchDashboardMetric("/api/v1/system/metrics/api", "API 指标暂时不可用。"),
    fetchDashboardMetric("/api/v1/system/metrics/imports", "导入指标暂时不可用。"),
    fetchDashboardMetric("/api/v1/system/metrics/ai", "AI 指标暂时不可用。"),
  ]);
  if (readyResult.status === "fulfilled" && apiResult.status === "fulfilled") {
    const windowStartedAt = setServiceDashboard(readyResult.value, apiResult.value);
    windowLabel.textContent = windowStartedAt ? `进程指标窗口开始于 ${formatTime(windowStartedAt)}；刷新于 ${formatTime(new Date().toISOString())}` : `刷新于 ${formatTime(new Date().toISOString())}`;
  } else {
    metricText("#service-dashboard-status", "暂时不可用");
    metricText("#service-readiness", "—"); metricText("#service-readiness-detail", "服务或 API 指标暂时无法读取");
    metricText("#service-api-total", "—"); metricText("#service-api-error-rate", "—"); metricText("#service-api-p95", "—");
    windowLabel.textContent = "服务指标暂时无法读取，请稍后刷新。";
  }
  if (importResult.status === "fulfilled") setImportDashboard(importResult.value);
  else setImportDashboardUnavailable(importResult.reason.message || "正式导入指标尚未配置。" );
  if (aiResult.status === "fulfilled") setAiDashboard(aiResult.value);
  else setAiDashboardUnavailable(aiResult.reason.message || "AI 指标暂时无法读取。" );
}
document.querySelector("#refresh-dashboard").addEventListener("click", refreshDashboard);

const loginDialog = document.querySelector("#login-dialog");
function csrfToken() { return document.cookie.split("; ").find((item) => item.startsWith("qa_core_csrf="))?.split("=")[1] || ""; }
function setSignedInUser(userId) {
  signedInUserId = userId;
  const isMockExperience = userId === MOCK_EXPERIENCE_USER_ID;
  authAction.textContent = isMockExperience ? "Mock 体验中" : "退出登录";
  authAction.disabled = isMockExperience;
  authAction.setAttribute("aria-label", isMockExperience ? "当前为本地 Mock 体验模式，无需登录" : "退出登录");
}
function setSignedOut() {
  signedInUserId = null;
  authAction.textContent = "管理员登录";
  authAction.disabled = false;
  authAction.setAttribute("aria-label", "管理员登录");
}
function handleAuthenticationRequired(response) {
  if (response.status !== 401) return;
  setSignedOut();
  document.querySelector("#login-result").textContent = "登录状态已失效，请重新登录后继续。";
  if (!loginDialog.open) loginDialog.showModal();
}
async function refreshLoginState() {
  try { const response = await fetch("/api/v1/auth/me"); if (!response.ok) throw new Error(); const body = await response.json(); setSignedInUser(body.user_id); } catch (_) { setSignedOut(); }
}
authAction.addEventListener("click", async () => {
  if (!signedInUserId) { loginDialog.showModal(); return; }
  try {
    const response = await fetch("/api/v1/auth/logout", { method: "POST", headers: { "X-CSRF-Token": csrfToken() } });
    if (!response.ok) { const body = await response.json(); throw new Error(apiErrorMessage(response, body, "退出登录失败。")); }
    setSignedOut(); document.querySelector("#login-result").textContent = "已退出登录。";
  } catch (error) { document.querySelector("#login-result").textContent = error.message; }
});
document.querySelector("#login-submit").addEventListener("click", async () => {
  const result = document.querySelector("#login-result"); const name = document.querySelector("#login-name").value; const password = document.querySelector("#login-password").value;
  result.className = "form-result"; result.textContent = "正在验证登录…";
  try { const response = await fetch("/api/v1/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ login_name: name, password }) }); const body = await response.json(); if (!response.ok) throw new Error(apiErrorMessage(response, body, "登录失败。")); result.classList.add("is-success"); result.textContent = `已登录：${body.user_id}`; setSignedInUser(body.user_id); loginDialog.close(); if (location.hash === "#tasks") refreshTaskStatus(); if (location.hash === "#studio") loadStudio(); } catch (error) { result.textContent = error.message; }
});
refreshLoginState();

async function submitFeedback({ feedbackKind, category, turn = null }) {
  if (!signedInUserId) throw new Error("请先登录管理员账号，再提交反馈。");
  const headers = { "Content-Type": "application/json" };
  const token = csrfToken();
  if (token) headers["X-CSRF-Token"] = token;
  const response = await fetch("/api/v1/feedback", {
    method: "POST",
    headers,
    body: JSON.stringify({ session_id: sessionId, feedback_kind: feedbackKind, category, agent_run_id: turn?.agentRunId || undefined, execution_id: turn?.executionId || undefined }),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) { handleAuthenticationRequired(response); throw new Error(apiErrorMessage(response, body, "反馈提交失败。")); }
  return body;
}
document.querySelector("#send-feedback").addEventListener("click", async () => {
  const category = document.querySelector("#feedback-category").value;
  const result = document.querySelector("#feedback-result");
  result.textContent = "正在提交受控反馈…";
  try { const body = await submitFeedback({ feedbackKind: "needs_improvement", category }); result.textContent = body.persistence === "postgresql_persisted" ? "反馈已持久化并进入管理员处理队列。" : "反馈已在本地 Mock 队列登记（进程重启后清空）。"; } catch (error) { result.textContent = error.message; }
});
document.querySelector("#chat-history").addEventListener("click", async (event) => {
  const retryButton = event.target.closest(".retry-turn");
  if (retryButton) {
    const previous = chatTurns.find((item) => item.id === retryButton.dataset.turnId);
    if (previous) await askQuestion({ retryQuestion: previous.question });
    return;
  }
  const button = event.target.closest(".feedback-vote");
  if (!button) return;
  const turn = chatTurns.find((item) => item.id === button.dataset.turnId);
  if (!turn) return;
  button.disabled = true;
  try {
    await submitFeedback({ feedbackKind: button.dataset.vote, category: "answer_quality", turn });
    turn.feedbackSubmitted = true;
    saveChatTurns();
    renderChatHistory();
  } catch (error) {
    button.disabled = false;
    document.querySelector("#feedback-result").textContent = error.message;
  }
});


// ---------- Agent Studio ----------
const DOMAIN_LABELS = {
  retail_ops: "零售运营",
  finance: "财务",
  sales_crm: "销售 CRM",
  customer_service: "智能客服",
  data_analysis: "数据分析",
};
const DOMAIN_ORDER = ["retail_ops", "finance", "sales_crm", "customer_service", "data_analysis"];
const DOMAIN_UNKNOWN = "未归类";
const STUDIO_STATE_LABELS = {
  ready: "已就绪",
  fixed_graph_ready: "固定图已就绪",
  disabled: "未启用",
  not_implemented: "未启用",
  local_single_workspace: "本机单工作区",
  qa_core: "QA Core",
  pi: "Pi Agent",
  multi_agent_fixed_graph: "固定图 Agent",
  multi_agent_supervisor: "Supervisor Agent",
  mock_ephemeral: "Mock 易失记录",
  postgresql_persisted: "PostgreSQL 持久记录",
  registry_only: "代码注册表",
  draft: "候选草稿",
  evaluated: "评测已通过",
  tool_checked: "工具权限已通过",
  security_checked: "安全已通过",
  regression_checked: "回归已通过",
  awaiting_approval: "等待管理员批准",
  approved: "已批准",
  canary: "灰度中",
  active: "稳定运行",
  superseded: "已替代",
  rejected: "门禁未通过",
  rolled_back: "已回滚",
  CONFIGURED_NOT_VERIFIED: "已配置待验证",
};

function domainLabel(domain) { return DOMAIN_LABELS[domain] || domain || DOMAIN_UNKNOWN; }
function studioStateLabel(value) { return STUDIO_STATE_LABELS[value] || "未知状态"; }

function studioJson(path) {
  return fetch(path).then(async (response) => {
    handleAuthenticationRequired(response);
    if (response.status === 503) throw new Error("记录或定义服务未配置");
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "读取失败");
    return body;
  });
}

function studioTag(text) { return `<span class="tag">${escapeHtml(text)}</span>`; }
function studioAttribute(text) { return escapeHtml(text).replaceAll('"', "&quot;").replaceAll("'", "&#39;"); }

function studioSkillCard(skill) {
  const path = skill.source_path || "";
  return `<article class="agent-skill-item">
    <div class="agent-skill-heading"><strong>${escapeHtml(skill.title || skill.name)}</strong>${studioTag(skill.name)}</div>
    <p>${escapeHtml(skill.description || "尚未登记职责摘要。")}</p>
    <div class="agent-skill-revision">内容版本 ${escapeHtml(skill.revision || "未登记")}</div>
    <div class="agent-skill-source"><code>${escapeHtml(path)}</code><button type="button" class="skill-copy-button" data-skill-path="${studioAttribute(path)}">复制路径</button></div>
  </article>`;
}

async function copyStudioText(text) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const temporary = document.createElement("textarea");
  temporary.value = text;
  temporary.setAttribute("readonly", "");
  temporary.style.position = "fixed";
  temporary.style.opacity = "0";
  document.body.appendChild(temporary);
  temporary.select();
  const copied = document.execCommand("copy");
  temporary.remove();
  if (!copied) throw new Error("clipboard unavailable");
}

function studioGroupedByDomain(items) {
  const grouped = new Map();
  for (const item of Array.isArray(items) ? items : []) {
    const key = DOMAIN_ORDER.includes(item.domain) ? item.domain : DOMAIN_UNKNOWN;
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(item);
  }
  return grouped;
}

function studioDomainSection(title, domain, cards) {
  const safeCards = Array.isArray(cards) ? cards : [];
  return `<section class="domain-section"><h4 class="domain-heading">${studioTag(domainLabel(domain))} ${escapeHtml(title)}</h4>${safeCards.join("") || '<p class="helper-text">当前没有可展示的定义。</p>'}</section>`;
}

function renderStudioUnavailable(selector, label) {
  const target = document.querySelector(selector);
  target.innerHTML = `<p class="helper-text">${escapeHtml(label)}暂时不可用。可点击“刷新 Studio”重试；其他面板仍可正常查看。</p>`;
}

async function loadStudio() {
  const result = document.querySelector("#studio-result");
  result.textContent = "正在刷新 Studio…";
  result.classList.remove("is-success");
  const [platformResult, agentsResult, workflowsResult, runsResult, releasesResult] = await Promise.allSettled([
    studioJson("/api/v1/agents/platform"),
    studioJson("/api/v1/agents"),
    studioJson("/api/v1/workflows"),
    studioJson("/api/v1/agent-runs"),
    studioJson("/api/v1/releases"),
  ]);
  const unavailablePanels = [];
  if (platformResult.status === "fulfilled") {
    const platform = platformResult.value;
    document.querySelector("#platform-state").textContent = studioStateLabel(platform.control_plane_state);
    document.querySelector("#execution-state").textContent = studioStateLabel(platform.workflow_execution_state);
    document.querySelector("#agent-count").textContent = platform.registered_agent_count ?? "—";
    document.querySelector("#workflow-count").textContent = platform.registered_workflow_count ?? "—";
    document.querySelector("#skill-count").textContent = platform.registered_skill_count ?? "—";
    document.querySelector("#tool-count").textContent = platform.registered_tool_count ?? "—";
    document.querySelector("#runtime-mode").textContent = studioStateLabel(platform.active_runtime);
    document.querySelector("#runtime-mode-detail").textContent = platform.active_runtime_ref || "未提供运行时引用";
    document.querySelector("#recording-mode").textContent = studioStateLabel(platform.run_recording_state);
    document.querySelector("#recording-mode-detail").textContent = platform.run_recording_state === "mock_ephemeral"
      ? "仅公开合成 Mock；进程重启后清空"
      : platform.run_recording_state === "postgresql_persisted"
        ? "白名单元数据持久化，不含问题或答案正文"
        : "尚未启用；请检查记录开关和运行配置";
    document.querySelector("#definition-store-detail").textContent = platform.definition_store_state === "postgresql_persisted"
      ? "PostgreSQL 草稿、发布与版本锁"
      : "当前从代码注册表加载；无法在线维护定义";
    document.querySelector("#studio-runs-hint").textContent = platform.run_recording_state === "mock_ephemeral"
      ? "Mock 执行轨迹仅保留在当前进程"
      : platform.run_recording_state === "postgresql_persisted"
        ? "只显示白名单元数据与步骤状态"
        : "记录服务未启用";
    renderStudioDomains(platform.domains);
  } else {
    unavailablePanels.push("平台状态");
    ["#platform-state", "#execution-state", "#agent-count", "#workflow-count", "#skill-count", "#tool-count", "#runtime-mode", "#recording-mode"].forEach((selector) => { document.querySelector(selector).textContent = "暂时不可用"; });
    document.querySelector("#runtime-mode-detail").textContent = "平台状态不可用";
    document.querySelector("#recording-mode-detail").textContent = "平台状态不可用";
    document.querySelector("#definition-store-detail").textContent = "平台状态不可用";
    document.querySelector("#studio-runs-hint").textContent = "记录状态暂时不可用";
    document.querySelector("#studio-domain-list").textContent = "暂时不可用";
  }
  if (agentsResult.status === "fulfilled" && Array.isArray(agentsResult.value)) {
    renderStudioAgents(agentsResult.value);
  } else {
    unavailablePanels.push("Agent 目录");
    renderStudioUnavailable("#studio-agent-list", "Agent 目录");
  }
  if (workflowsResult.status === "fulfilled" && Array.isArray(workflowsResult.value)) {
    renderStudioWorkflows(workflowsResult.value);
  } else {
    unavailablePanels.push("工作流");
    renderStudioUnavailable("#studio-workflow-list", "工作流");
  }
  if (runsResult.status === "fulfilled" && Array.isArray(runsResult.value)) {
    renderStudioRuns(runsResult.value);
  } else {
    renderStudioRuns(null);
  }
  if (releasesResult.status === "fulfilled" && Array.isArray(releasesResult.value)) {
    renderStudioReleases(releasesResult.value);
  } else {
    renderStudioReleases(null);
  }
  await renderStudioEval();
  if (!unavailablePanels.length) {
    result.textContent = "Studio 已刷新";
    result.classList.add("is-success");
  } else {
    result.textContent = `${unavailablePanels.join("、")}暂时不可用，其余面板已刷新。`;
  }
}

function renderStudioDomains(domains) {
  const target = document.querySelector("#studio-domain-list");
  if (!domains || !domains.length) {
    target.textContent = "—";
    return;
  }
  target.innerHTML = domains.map((item) => studioTag(
    `${domainLabel(item.domain)} ${item.registered_agent_count}/${item.workflow_count}`,
  )).join(" ");
}

function renderStudioAgents(agents) {
  const container = document.querySelector("#studio-agent-list");
  if (!agents || !agents.length) {
    container.innerHTML = '<p class="helper-text">暂无已登记 Agent。</p>';
    return;
  }
  const grouped = studioGroupedByDomain(agents);
  container.innerHTML = [...grouped.entries()].map(([domain, items]) =>
    studioDomainSection("域内 Agent", domain, items.map((agent) => `
      <article class="task-card">
        <h3>${escapeHtml(agent.display_name)} <span class="helper-text">${escapeHtml(agent.agent_key)}@${escapeHtml(agent.version)}</span></h3>
        <p class="task-meta">${escapeHtml(agent.description)}</p>
        <p class="task-meta">${studioTag(agent.role)} ${studioTag(agent.state)} ${studioTag(domainLabel(agent.domain))} ${studioTag("只读")}
           ${agent.tool_names && agent.tool_names.length ? agent.tool_names.map((name) => studioTag(name)).join(" ") : ""}
           ${agent.can_delegate ? studioTag("可委派") : ""}</p>
        <section class="agent-skills" aria-label="${studioAttribute(agent.display_name)} 的规范 Skills">
          <div class="agent-skills-title"><span>规范 Skills</span><small>${escapeHtml((agent.skills || []).length)} 项</small></div>
          <div class="agent-skill-list">${(agent.skills || []).map(studioSkillCard).join("") || '<p class="helper-text">尚未绑定 Skill。</p>'}</div>
        </section>
        ${agent.row_version ? `<div class="form-actions studio-workflow-actions">
          <button class="secondary-button" type="button" data-agent-history="${studioAttribute(agent.agent_key)}">版本与发布</button>
          <button class="secondary-button" type="button" data-agent-draft-toggle="${studioAttribute(agent.agent_key)}" data-agent-source-version="${studioAttribute(agent.version)}">维护草稿</button>
        </div>
        <div class="studio-workflow-history" data-agent-history-result="${studioAttribute(agent.agent_key)}"></div>
        <form class="studio-draft-form" data-agent-draft-form="${studioAttribute(agent.agent_key)}" hidden>
          <p class="helper-text">在线维护仅可复制现有版本并修改名称、说明。Skill、工具、角色、模型策略、委派和只读边界全部继承，不能在此编辑。</p>
          <div class="import-grid"><label>来源版本<input name="source_version" value="${studioAttribute(agent.version)}" readonly /></label><label>新草稿版本<input name="version" maxlength="16" placeholder="例如：v2" required /></label></div>
          <label>显示名称<input name="display_name" maxlength="128" value="${studioAttribute(agent.display_name)}" required /></label>
          <label>说明<textarea name="description" maxlength="512" required>${escapeHtml(agent.description)}</textarea></label>
          <div class="form-actions"><button class="secondary-button" type="button" data-validate-agent="${studioAttribute(agent.agent_key)}">校验草稿</button><button class="primary-button" type="submit">创建草稿</button><span class="form-result" data-agent-draft-result="${studioAttribute(agent.agent_key)}"></span></div>
        </form>` : ""}
      </article>`),
    )).join("");
  container.querySelectorAll("[data-skill-path]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        await copyStudioText(button.dataset.skillPath || "");
        button.textContent = "已复制";
      } catch (_error) {
        button.textContent = "复制失败";
      }
      window.setTimeout(() => { button.textContent = "复制路径"; }, 1400);
    });
  });
  container.querySelectorAll("[data-agent-history]").forEach((button) =>
    button.addEventListener("click", () => showAgentHistory(button.dataset.agentHistory)),
  );
  container.querySelectorAll("[data-agent-draft-toggle]").forEach((button) =>
    button.addEventListener("click", () => {
      const form = container.querySelector(`[data-agent-draft-form="${button.dataset.agentDraftToggle}"]`);
      if (form) form.hidden = !form.hidden;
    }),
  );
  container.querySelectorAll("[data-validate-agent]").forEach((button) =>
    button.addEventListener("click", () => validateAgentDraft(button.dataset.validateAgent)),
  );
  container.querySelectorAll("[data-agent-draft-form]").forEach((form) =>
    form.addEventListener("submit", (event) => createAgentDraft(event, form.dataset.agentDraftForm)),
  );
}

function agentDraftPayload(agentKey) {
  const form = document.querySelector(`[data-agent-draft-form="${agentKey}"]`);
  if (!form) throw new Error("Agent 草稿表单不可用");
  return Object.fromEntries(new FormData(form).entries());
}

function agentDraftResult(agentKey) {
  return document.querySelector(`[data-agent-draft-result="${agentKey}"]`);
}

async function validateAgentDraft(agentKey) {
  const result = agentDraftResult(agentKey);
  result.classList.remove("is-success");
  result.textContent = "正在校验…";
  try {
    const response = await fetch(`/api/v1/agents/${encodeURIComponent(agentKey)}/validate`, {
      method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken() },
      body: JSON.stringify(agentDraftPayload(agentKey)),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "校验失败");
    result.textContent = `校验通过：${(body.checks || []).join("、")}`;
    result.classList.add("is-success");
  } catch (error) { result.textContent = error.message; }
}

async function createAgentDraft(event, agentKey) {
  event.preventDefault();
  const result = agentDraftResult(agentKey);
  result.classList.remove("is-success");
  result.textContent = "正在创建草稿…";
  try {
    const response = await fetch(`/api/v1/agents/${encodeURIComponent(agentKey)}/drafts`, {
      method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken() },
      body: JSON.stringify(agentDraftPayload(agentKey)),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "创建草稿失败");
    result.textContent = `${body.agent_key}@${body.version} 草稿已创建`;
    result.classList.add("is-success");
    await showAgentHistory(agentKey);
  } catch (error) { result.textContent = error.message; }
}

function agentEffectiveTime() {
  const value = window.prompt("请输入生效时间（本机时区，留空表示 10 分钟后）：", "");
  if (value === null) return null;
  if (!value.trim()) return new Date(Date.now() + 10 * 60 * 1000).toISOString();
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) throw new Error("生效时间格式无效");
  return parsed.toISOString();
}

async function showAgentHistory(agentKey) {
  const holder = document.querySelector(`[data-agent-history-result="${agentKey}"]`);
  if (!holder) return;
  holder.textContent = "正在读取版本…";
  try {
    const versions = await studioJson(`/api/v1/agents/${encodeURIComponent(agentKey)}/versions`);
    if (!versions.length) { holder.textContent = "暂无可读取版本。"; return; }
    const items = versions.map((item) => {
      const action = item.state === "registered"
        ? `<button class="secondary-button" type="button" data-agent-baseline="${studioAttribute(agentKey)}" data-agent-version="${studioAttribute(item.version)}" data-agent-row-version="${studioAttribute(item.row_version || "")}">登记稳定基线</button>`
        : item.state === "draft"
          ? `<button class="secondary-button" type="button" data-agent-candidate="${studioAttribute(agentKey)}" data-agent-version="${studioAttribute(item.version)}" data-agent-row-version="${studioAttribute(item.row_version || "")}">创建发布候选</button>`
          : "";
      return `<li><strong>${escapeHtml(item.version)}</strong> ${studioTag(studioStateLabel(item.state))}：只允许名称/说明变更，Skill 与权限继承。${action}</li>`;
    });
    holder.innerHTML = `<p class="helper-text">共保留 ${versions.length} 个版本。草稿需经 G1–G7、人工批准、灰度和自动回滚；发布候选会要求计划生效时间。</p><ul class="studio-version-list">${items.join("")}</ul>`;
    holder.querySelectorAll("[data-agent-baseline]").forEach((button) => button.addEventListener("click", () =>
      bootstrapAgentBaseline(button.dataset.agentBaseline, button.dataset.agentVersion, Number(button.dataset.agentRowVersion) || null),
    ));
    holder.querySelectorAll("[data-agent-candidate]").forEach((button) => button.addEventListener("click", () =>
      createAgentReleaseCandidate(button.dataset.agentCandidate, button.dataset.agentVersion, Number(button.dataset.agentRowVersion) || null),
    ));
  } catch (error) { holder.textContent = error.message; }
}

async function bootstrapAgentBaseline(agentKey, agentVersion, rowVersion) {
  const result = document.querySelector("#studio-result");
  result.classList.remove("is-success");
  try {
    if (!rowVersion) throw new Error("Agent 版本锁缺失，请刷新后重试");
    const response = await fetch(`/api/v1/agents/${encodeURIComponent(agentKey)}/release-baseline`, {
      method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken() },
      body: JSON.stringify({ agent_version: agentVersion, expected_agent_row_version: rowVersion }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "稳定基线登记失败");
    result.textContent = `${agentKey}@${agentVersion} 已登记为稳定回滚基线`;
    result.classList.add("is-success");
    await loadStudio();
  } catch (error) { result.textContent = error.message; }
}

async function createAgentReleaseCandidate(agentKey, agentVersion, rowVersion) {
  const result = document.querySelector("#studio-result");
  result.classList.remove("is-success");
  try {
    if (!rowVersion) throw new Error("Agent 版本锁缺失，请刷新后重试");
    const effectiveFrom = agentEffectiveTime();
    if (!effectiveFrom) return;
    const response = await fetch(`/api/v1/agents/${encodeURIComponent(agentKey)}/release-candidates`, {
      method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken() },
      body: JSON.stringify({ agent_version: agentVersion, expected_agent_row_version: rowVersion, effective_from: effectiveFrom }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "发布候选创建失败");
    result.textContent = `${agentKey}@${agentVersion} 候选已创建，下一步执行 G1–G4`;
    result.classList.add("is-success");
    await loadStudio();
  } catch (error) { result.textContent = error.message; }
}

function renderStudioWorkflows(workflows) {
  const container = document.querySelector("#studio-workflow-list");
  if (!workflows || !workflows.length) {
    container.innerHTML = '<p class="helper-text">暂无已登记工作流。</p>';
    return;
  }
  const grouped = studioGroupedByDomain(workflows);
  container.innerHTML = [...grouped.entries()].map(([domain, items]) =>
    studioDomainSection("域内工作流", domain, items.map((workflow) => `
      <article class="task-card">
        <h3>${escapeHtml(workflow.display_name)} <span class="helper-text">${escapeHtml(workflow.workflow_key)}@${escapeHtml(workflow.version)}</span></h3>
        <p class="task-meta">${escapeHtml(workflow.description)}</p>
        <p class="task-meta">${studioTag(workflow.state)} ${studioTag(workflow.execution_mode)}
           ${studioTag(domainLabel(workflow.domain))}
           ${workflow.route_intents.map((intent) => studioTag(intent)).join(" ")}</p>
        <p class="task-meta">步骤：${workflow.steps.map((step) => `${escapeHtml(step.step_key)}(${escapeHtml(step.agent_key)} · ${escapeHtml(step.timeout_ms)}ms · ${escapeHtml(step.max_attempts)} 次)`).join(" → ")}</p>
        ${workflow.row_version ? `<p class="task-meta">版本锁：${escapeHtml(workflow.row_version)}。发布治理会在候选创建、批准与推广时再次校验。</p>` : ""}
        <div class="form-actions studio-workflow-actions">
          <button class="secondary-button" type="button" data-workflow-history="${studioAttribute(workflow.workflow_key)}">版本与差异</button>
          ${workflow.row_version ? `<button class="secondary-button" type="button" data-workflow-draft-toggle="${studioAttribute(workflow.workflow_key)}" data-workflow-source-version="${studioAttribute(workflow.version)}">维护草稿</button>` : ""}
        </div>
        <div class="studio-workflow-history" data-workflow-history-result="${studioAttribute(workflow.workflow_key)}"></div>
        ${workflow.row_version ? `<form class="studio-draft-form" data-workflow-draft-form="${studioAttribute(workflow.workflow_key)}" hidden>
          <p class="helper-text">在线维护仅可复制现有版本并修改名称、说明。执行图、Agent 权限、工具和超时保持继承；创建草稿后，请在版本历史中登记候选并完成 G1–G7。</p>
          <div class="import-grid"><label>来源版本<input name="source_version" value="${studioAttribute(workflow.version)}" readonly /></label><label>新草稿版本<input name="version" maxlength="16" placeholder="例如：v2" required /></label></div>
          <label>显示名称<input name="display_name" maxlength="128" value="${studioAttribute(workflow.display_name)}" required /></label>
          <label>说明<textarea name="description" maxlength="512" required>${escapeHtml(workflow.description)}</textarea></label>
          <div class="form-actions"><button class="secondary-button" type="button" data-validate-workflow="${studioAttribute(workflow.workflow_key)}">校验草稿</button><button class="primary-button" type="submit">创建草稿</button><span class="form-result" data-workflow-draft-result="${studioAttribute(workflow.workflow_key)}"></span></div>
        </form>` : ""}
      </article>`),
    )).join("");
  container.querySelectorAll("[data-workflow-history]").forEach((button) =>
    button.addEventListener("click", () => showWorkflowHistory(button.dataset.workflowHistory)),
  );
  container.querySelectorAll("[data-workflow-draft-toggle]").forEach((button) =>
    button.addEventListener("click", () => {
      const form = container.querySelector(`[data-workflow-draft-form="${button.dataset.workflowDraftToggle}"]`);
      if (form) form.hidden = !form.hidden;
    }),
  );
  container.querySelectorAll("[data-validate-workflow]").forEach((button) =>
    button.addEventListener("click", () => validateWorkflowDraft(button.dataset.validateWorkflow)),
  );
  container.querySelectorAll("[data-workflow-draft-form]").forEach((form) =>
    form.addEventListener("submit", (event) => createWorkflowDraft(event, form.dataset.workflowDraftForm)),
  );
}

function workflowDraftPayload(workflowKey) {
  const form = document.querySelector(`[data-workflow-draft-form="${workflowKey}"]`);
  if (!form) throw new Error("草稿表单不可用");
  return Object.fromEntries(new FormData(form).entries());
}

function workflowDraftResult(workflowKey) {
  return document.querySelector(`[data-workflow-draft-result="${workflowKey}"]`);
}

async function validateWorkflowDraft(workflowKey) {
  const result = workflowDraftResult(workflowKey);
  result.classList.remove("is-success");
  result.textContent = "正在校验…";
  try {
    const response = await fetch(`/api/v1/workflows/${encodeURIComponent(workflowKey)}/validate`, {
      method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken() },
      body: JSON.stringify(workflowDraftPayload(workflowKey)),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "校验失败");
    result.textContent = `校验通过：${(body.checks || []).join("、")}`;
    result.classList.add("is-success");
  } catch (error) { result.textContent = error.message; }
}

async function createWorkflowDraft(event, workflowKey) {
  event.preventDefault();
  const result = workflowDraftResult(workflowKey);
  result.classList.remove("is-success");
  result.textContent = "正在创建草稿…";
  try {
    const response = await fetch(`/api/v1/workflows/${encodeURIComponent(workflowKey)}/drafts`, {
      method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken() },
      body: JSON.stringify(workflowDraftPayload(workflowKey)),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "创建草稿失败");
    result.textContent = `${body.workflow_key}@${body.version} 草稿已创建`;
    result.classList.add("is-success");
    await showWorkflowHistory(workflowKey);
  } catch (error) { result.textContent = error.message; }
}

async function showWorkflowHistory(workflowKey) {
  const holder = document.querySelector(`[data-workflow-history-result="${workflowKey}"]`);
  if (!holder) return;
  holder.textContent = "正在读取版本…";
  try {
    const versions = await studioJson(`/api/v1/workflows/${encodeURIComponent(workflowKey)}/versions`);
    if (!versions.length) { holder.textContent = "暂无可读取版本。"; return; }
    const newest = versions[0];
    const items = await Promise.all(versions.map(async (item) => {
      const diff = item.version === newest.version ? null : await studioJson(`/api/v1/workflows/${encodeURIComponent(workflowKey)}/diff?from_version=${encodeURIComponent(item.version)}&to_version=${encodeURIComponent(newest.version)}`);
      const fields = diff ? (diff.changed_fields.length ? diff.changed_fields.join("、") : "无定义字段差异") : "当前版本";
      const action = item.state === "registered"
        ? `<button class="secondary-button" type="button" data-release-baseline="${studioAttribute(workflowKey)}" data-release-version="${studioAttribute(item.version)}" data-release-row-version="${studioAttribute(item.row_version || "")}">登记稳定基线</button>`
        : item.state === "draft"
          ? `<button class="secondary-button" type="button" data-release-candidate="${studioAttribute(workflowKey)}" data-release-version="${studioAttribute(item.version)}" data-release-row-version="${studioAttribute(item.row_version || "")}">创建发布候选</button>`
          : "";
      return `<li><strong>${escapeHtml(item.version)}</strong> ${studioTag(studioStateLabel(item.state))}：${escapeHtml(fields)} ${action}</li>`;
    }));
    holder.innerHTML = `<p class="helper-text">共保留 ${versions.length} 个版本。已发布版本先登记稳定基线；草稿版本创建候选后才能进入评测和发布。</p><ul class="studio-version-list">${items.join("")}</ul>`;
    holder.querySelectorAll("[data-release-baseline]").forEach((button) => button.addEventListener("click", () =>
      bootstrapReleaseBaseline(button.dataset.releaseBaseline, button.dataset.releaseVersion, Number(button.dataset.releaseRowVersion) || null),
    ));
    holder.querySelectorAll("[data-release-candidate]").forEach((button) => button.addEventListener("click", () =>
      createReleaseCandidate(button.dataset.releaseCandidate, button.dataset.releaseVersion, Number(button.dataset.releaseRowVersion) || null),
    ));
  } catch (error) { holder.textContent = error.message; }
}

async function bootstrapReleaseBaseline(workflowKey, workflowVersion, rowVersion) {
  const result = document.querySelector("#studio-result");
  result.classList.remove("is-success");
  result.textContent = `正在登记 ${workflowKey}@${workflowVersion} 稳定基线…`;
  try {
    if (!rowVersion) throw new Error("工作流版本锁缺失，请刷新后重试");
    const response = await fetch(`/api/v1/workflows/${encodeURIComponent(workflowKey)}/release-baseline`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken() },
      body: JSON.stringify({ workflow_version: workflowVersion, expected_workflow_row_version: rowVersion }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "稳定基线登记失败");
    result.textContent = `${workflowKey}@${workflowVersion} 已登记为稳定回滚基线`;
    result.classList.add("is-success");
    await loadStudio();
  } catch (error) {
    result.textContent = error.message;
  }
}

async function createReleaseCandidate(workflowKey, workflowVersion, rowVersion) {
  const result = document.querySelector("#studio-result");
  result.classList.remove("is-success");
  result.textContent = `正在创建 ${workflowKey}@${workflowVersion} 发布候选…`;
  try {
    if (!rowVersion) throw new Error("工作流版本锁缺失，请刷新后重试");
    const response = await fetch(`/api/v1/workflows/${encodeURIComponent(workflowKey)}/release-candidates`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken() },
      body: JSON.stringify({ workflow_version: workflowVersion, expected_workflow_row_version: rowVersion }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "发布候选创建失败");
    result.textContent = `${workflowKey}@${workflowVersion} 候选已创建，下一步执行 G1–G4`;
    result.classList.add("is-success");
    await loadStudio();
  } catch (error) {
    result.textContent = error.message;
  }
}

function nextRolloutPercent(candidate) {
  if (candidate.state === "approved") return 10;
  return ({ 10: 25, 25: 50, 50: 100 })[candidate.rollout_percent] || null;
}

function releaseActionMarkup(candidate) {
  const attrs = `data-release-id="${studioAttribute(candidate.release_id)}" data-release-row-version="${studioAttribute(candidate.row_version)}"`;
  if (candidate.state === "draft") return `<button class="secondary-button" type="button" data-release-action="evaluate" ${attrs}>执行 G1–G4</button>`;
  if (candidate.state === "regression_checked") return `<button class="secondary-button" type="button" data-release-action="approval-request" ${attrs}>提交人工批准</button>`;
  if (candidate.state === "awaiting_approval") return `<button class="primary-button" type="button" data-release-action="approve" ${attrs}>管理员批准</button>`;
  if (candidate.state === "approved" || candidate.state === "canary") {
    const percent = nextRolloutPercent(candidate);
    if (percent) return `<button class="secondary-button" type="button" data-release-action="rollout" data-release-percent="${percent}" ${attrs}>推进至 ${percent}% 灰度</button>`;
    if (candidate.rollout_percent === 100) return `<button class="primary-button" type="button" data-release-action="promote" ${attrs}>推广为稳定版本</button>`;
  }
  if (["approved", "canary", "active"].includes(candidate.state)) return `<button class="secondary-button" type="button" data-release-action="rollback" ${attrs}>回滚到稳定版本</button>`;
  return "";
}

function renderStudioReleases(candidates) {
  const container = document.querySelector("#studio-release-list");
  const hint = document.querySelector("#studio-release-hint");
  if (candidates === null) {
    hint.textContent = "发布治理存储暂时不可用";
    container.innerHTML = '<p class="helper-text">发布治理需要 PostgreSQL 迁移与管理员登录；其余 Studio 面板仍可使用。</p>';
    return;
  }
  hint.textContent = candidates.length ? `共 ${candidates.length} 个候选` : "暂无发布候选";
  if (!candidates.length) {
    container.innerHTML = '<p class="helper-text">先在“执行图与发布”的版本历史中登记已有稳定版本，再为草稿创建候选。</p>';
    return;
  }
  container.innerHTML = candidates.map((candidate) => {
    const isAgentLifecycle = candidate.workflow_key && candidate.workflow_key.startsWith("agent:");
    const subjectKey = isAgentLifecycle ? candidate.workflow_key.slice("agent:".length) : candidate.workflow_key;
    const subjectLabel = isAgentLifecycle ? "Agent" : "工作流";
    const gates = candidate.gate_summary || {};
    const gateTags = ["route_accuracy", "tool_success_rate", "evidence_completeness"]
      .filter((name) => typeof gates[name] === "number")
      .map((name) => studioTag(`${name.replaceAll("_", " ")} ${Math.round(gates[name] * 100)}%`))
      .join(" ");
    return `<article class="task-card">
      <h3>${subjectLabel} · ${escapeHtml(subjectKey)}@${escapeHtml(candidate.workflow_version)} ${studioTag(studioStateLabel(candidate.state))}</h3>
      <p class="task-meta">灰度 ${escapeHtml(candidate.rollout_percent)}% · 版本锁 ${escapeHtml(candidate.workflow_row_version)} · 健康失败 ${escapeHtml(candidate.health_failure_count)}</p>
      <p class="task-meta">评测快照 ${escapeHtml(candidate.baseline_ref)} ${gateTags}</p>
      ${candidate.effective_from ? `<p class="task-meta">计划生效：${escapeHtml(new Date(candidate.effective_from).toLocaleString())}</p>` : ""}
      ${candidate.rollback_reason ? `<p class="task-failure">回滚/拒绝原因：${escapeHtml(candidate.rollback_reason)}</p>` : ""}
      <div class="form-actions">${releaseActionMarkup(candidate)}</div>
    </article>`;
  }).join("");
  container.querySelectorAll("[data-release-action]").forEach((button) => button.addEventListener("click", () =>
    runReleaseAction(
      button.dataset.releaseId,
      button.dataset.releaseAction,
      Number(button.dataset.releaseRowVersion) || null,
      Number(button.dataset.releasePercent) || null,
    ),
  ));
}

async function runReleaseAction(releaseId, action, rowVersion, percent = null) {
  const result = document.querySelector("#studio-result");
  result.classList.remove("is-success");
  result.textContent = "正在执行发布治理操作…";
  try {
    if (!releaseId || !rowVersion) throw new Error("候选版本锁缺失，请刷新后重试");
    const body = action === "rollout"
      ? { expected_row_version: rowVersion, percent }
      : { expected_row_version: rowVersion };
    const response = await fetch(`/api/v1/releases/${encodeURIComponent(releaseId)}/${encodeURIComponent(action)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken() },
      body: JSON.stringify(body),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || "发布治理操作失败");
    result.textContent = `候选已更新：${studioStateLabel(payload.state)}`;
    result.classList.add("is-success");
    await loadStudio();
  } catch (error) {
    result.textContent = error.message;
  }
}

function renderStudioRuns(runs) {
  const container = document.querySelector("#studio-run-list");
  if (runs === null) {
    container.innerHTML = '<p class="helper-text">运行记录当前不可用。请先查看上方“运行轨迹”状态；Mock 模式仅保存在当前进程，Pilot 需要记录开关与 PostgreSQL。</p>';
    return;
  }
  if (!runs.length) {
    container.innerHTML = '<p class="helper-text">暂无运行记录；发布工作流并启用多 Agent 运行时后产生。</p>';
    return;
  }
  container.innerHTML = runs.map((run) => {
    const traceTags = [
      run.release_ref ? studioTag(`发布 ${run.release_ref}`) : "",
      run.execution_agent_key ? studioTag(`调用 Agent ${run.execution_agent_key}`) : "",
      run.policy_ref ? studioTag(`策略 ${run.policy_ref}`) : "",
      run.skill_revisions && run.skill_revisions.length ? studioTag(`Skill ${run.skill_revisions.length}`) : "",
      studioTag(`工具 ${run.tool_elapsed_ms || 0}ms`),
      run.retry_count ? studioTag(`重试 ${run.retry_count}`) : "",
      run.model_latency_ms !== null && run.model_latency_ms !== undefined ? studioTag(`模型 ${run.model_latency_ms}ms`) : "",
      studioTag(`Token ${run.token_status || "unknown"}`),
      studioTag(`成本 ${run.cost_status || "unknown"}`),
      run.degraded_path ? studioTag(`降级 ${run.degraded_path}`) : "",
    ].filter(Boolean).join(" ");
    return `
    <article class="task-card" data-run-id="${studioAttribute(run.run_id)}">
      <h3>${escapeHtml(run.workflow_key)}@${escapeHtml(run.workflow_version)} <span class="helper-text">${escapeHtml(run.answer_mode)}</span></h3>
      <p class="task-meta">${studioTag(run.run_state)} 耗时 ${escapeHtml(run.total_elapsed_ms)} ms
         ${run.reason_code ? studioTag(run.reason_code) : ""}
         ${run.model_called ? studioTag("模型") : studioTag("无模型")}
         <span class="helper-text">${escapeHtml(run.created_at || "")}</span></p>
      <p class="task-meta studio-run-tags">${traceTags}</p>
      ${run.parent_run_id ? `<p class="task-meta">父运行：${escapeHtml(run.parent_run_id)}</p>` : ""}
      ${run.idempotency_ref ? `<p class="task-meta">幂等引用：${escapeHtml(run.idempotency_ref)}</p>` : ""}
      <div class="form-actions studio-run-actions"><button class="secondary-button" type="button" data-run-detail>查看安全步骤详情</button></div>
      <div class="run-steps" hidden aria-live="polite"></div>
    </article>`;
  }).join("");
  container.querySelectorAll("[data-run-detail]").forEach((button) =>
    button.addEventListener("click", () => toggleRunSteps(button.closest("[data-run-id]"))),
  );
}

async function toggleRunSteps(card) {
  if (!card) return;
  const holder = card.querySelector(".run-steps");
  const button = card.querySelector("[data-run-detail]");
  if (!holder.hidden) {
    holder.hidden = true;
    button.textContent = "查看安全步骤详情";
    return;
  }
  holder.hidden = false;
  button.textContent = "收起步骤详情";
  holder.textContent = "正在读取安全步骤元数据…";
  try {
    const detail = await studioJson(`/api/v1/agent-runs/${card.dataset.runId}`);
    const detailTags = [
      detail.release_ref ? studioTag(`发布 ${detail.release_ref}`) : "",
      detail.execution_agent_key ? studioTag(`调用 Agent ${detail.execution_agent_key}`) : "",
      detail.policy_ref ? studioTag(`策略 ${detail.policy_ref}`) : "",
      detail.skill_revisions && detail.skill_revisions.length ? studioTag(`Skill：${detail.skill_revisions.join("、")}`) : "",
      studioTag(`工具耗时 ${detail.tool_elapsed_ms || 0}ms`),
      studioTag(`重试 ${detail.retry_count || 0}`),
      studioTag(`Token ${detail.token_status || "unknown"}`),
      studioTag(`成本 ${detail.cost_status || "unknown"}`),
    ].filter(Boolean).join(" ");
    const steps = Array.isArray(detail.steps) ? detail.steps : [];
    holder.innerHTML = `<p class="task-meta studio-run-detail-summary">${detailTags || "仅返回白名单轨迹元数据。"}</p>
      <ol class="studio-run-step-list">${steps.map((step) => {
        const failed = step.step_state === "failed";
        const tags = [
          studioTag(step.step_state),
          studioTag(`${step.elapsed_ms}ms`),
          step.tool_name ? studioTag(step.tool_name) : "",
          step.retry_count ? studioTag(`重试 ${step.retry_count}`) : "",
          step.reason_code ? studioTag(step.reason_code) : "",
        ].filter(Boolean).join(" ");
        return `<li class="${failed ? "is-failed" : ""}"><strong>${escapeHtml(step.step_key)}</strong><span>${escapeHtml(step.agent_key)}</span><div>${tags}</div></li>`;
      }).join("") || "<li>本次运行没有可展示的步骤元数据。</li>"}</ol>`;
  } catch (error) {
    holder.textContent = error.message;
  }
}

document.querySelector("#refresh-studio").addEventListener("click", loadStudio);


async function renderStudioEval() {
  const container = document.querySelector("#studio-eval-list");
  try {
    const baseline = await studioJson("/api/v1/agents/eval-baseline");
    const pct = (value) => `${Math.round((value || 0) * 100)}%`;
    container.innerHTML = `
      <article class="task-card">
        <h3>合成评测基线 <span class="helper-text">${escapeHtml(baseline.contract_version)}</span></h3>
        <p class="task-meta">${studioTag("路由准确 " + pct(baseline.route_accuracy))}
           ${studioTag("工具成功 " + pct(baseline.tool_success_rate))}
           ${studioTag("证据完整 " + pct(baseline.evidence_completeness))}
           ${studioTag(baseline.model_called ? "调用模型" : "无模型")}
           <span class="helper-text">共 ${escapeHtml(baseline.case_count)} 题，总耗时 ${escapeHtml(baseline.total_elapsed_ms)} ms</span></p>
        ${baseline.failed_shapes && baseline.failed_shapes.length
          ? `<p class="task-meta">未达标形态：${baseline.failed_shapes.map((item) => studioTag(item)).join(" ")}</p>`
          : ""}
      </article>`;
  } catch (error) {
    container.innerHTML = `<p class="helper-text">${escapeHtml(error.message)}</p>`;
  }
}
