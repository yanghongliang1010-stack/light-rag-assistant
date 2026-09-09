const sessionId = `web-${crypto.randomUUID()}`;
const navLinks = document.querySelectorAll("[data-view]");
const panels = document.querySelectorAll("[data-view-panel]");
const pageTitle = document.querySelector("#page-title");
const authAction = document.querySelector("#auth-action");
const titles = { question: "运营问答", catalog: "商品目录", knowledge: "知识库", import: "数据导入", tasks: "任务状态", dashboard: "系统看板", studio: "Agent Studio", feedback: "反馈" };
const answerModeLabels = { local_tool: "业务数据", authorized_rag: "授权知识库", evidence_unavailable: "数据待补充", clarify_required: "需要补充条件", mixed_local_evidence_fallback: "数据与知识", local_retrieval: "知识检索" };
const dataModeLabels = { public_synthetic_demo: "公开演示", pilot_published_data: "已发布数据", pilot_no_published_data: "等待发布", pilot_status_unavailable: "状态待确认" };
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

const CHAT_STORAGE_KEY = "qa-core-chat-turns-v1";
const MAX_SAVED_TURNS = 20;
let chatTurns = loadChatTurns();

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
  return `${sources ? `<ul>${sources}</ul>` : `<p>${fallback}</p>`}<p class="retrieval-mode">运行模式：${escapeHtml(turn.retrievalMode || "not_applicable")}</p>`;
}

function turnHtml(turn) {
  const modeLabel = turn.status === "pending" ? "处理中" : turn.status === "error" ? "需要处理" : (answerModeLabels[turn.answerMode] || "系统处理");
  const assistantText = turn.status === "pending" ? '<span class="typing-dots" aria-label="正在生成回答"><i></i><i></i><i></i></span>' : escapeHtml(turn.answer || "暂时没有返回内容。");
  return `<article class="message-row user-row"><div class="message-column"><div class="message-meta"><strong>我</strong><span>${escapeHtml(turn.time)}</span></div><div class="message-bubble user-bubble"><p>${escapeHtml(turn.question)}</p></div></div><span class="message-avatar user-avatar" aria-hidden="true">我</span></article><article class="message-row assistant-row"><span class="message-avatar" aria-hidden="true">Q</span><div class="message-column"><div class="message-meta"><strong>QA Core</strong><span>${escapeHtml(turn.time)}</span></div><div class="message-bubble assistant-bubble ${turn.status === "error" ? "is-error" : ""}"><div class="answer-heading"><strong>${turn.status === "error" ? "暂时无法完成问答" : "系统回答"}</strong><span class="tag">${escapeHtml(modeLabel)}</span></div><p class="answer-text">${assistantText}</p><details class="evidence-details" ${turn.status === "pending" ? "" : "open"}><summary>来源与处理口径</summary><div class="evidence">${evidenceHtml(turn)}</div></details>${turn.status === "pending" ? "" : '<div class="inline-feedback"><span>这条回答是否有帮助？</span><button class="outline-button feedback-vote" type="button" data-vote="helpful">有帮助</button><button class="outline-button feedback-vote" type="button" data-vote="not-helpful">需改进</button></div>'}</div></div></article>`;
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
  if (scroll) requestAnimationFrame(() => { history.scrollTop = history.scrollHeight; });
}

async function askQuestion() {
  const input = document.querySelector("#question-input");
  const question = input.value.trim();
  if (!question) { input.focus(); return; }
  if (!signedInUserId) {
    document.querySelector("#login-result").textContent = "请先登录管理员账号，再继续问答。";
    if (!loginDialog.open) loginDialog.showModal();
    return;
  }
  const turn = { id: crypto.randomUUID(), question, time: new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false }), status: "pending", answer: "", answerMode: "", sources: [], routingReason: "", retrievalMode: "" };
  chatTurns.push(turn);
  input.value = "";
  document.querySelector("#question-count").textContent = "0";
  saveChatTurns();
  renderChatHistory({ scroll: true });
  try {
    const response = await fetch("/api/v1/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question, session_id: sessionId }) });
    const body = await response.json();
    if (!response.ok) {
      handleAuthenticationRequired(response);
      throw new Error(apiErrorMessage(response, body, "问答接口暂时不可用。"));
    }
    Object.assign(turn, { status: "complete", answer: body.answer, answerMode: body.answer_mode, sources: body.sources || [], routingReason: body.routing_reason || "", retrievalMode: body.retrieval_mode || "" });
  } catch (error) {
    Object.assign(turn, { status: "error", answer: error.message, answerMode: "error", sources: [], routingReason: "请确认登录状态和服务状态后重试。", retrievalMode: "not_applicable" });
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
  return `<article class="task-card"><h3>${escapeHtml(task.state_label)}</h3><p class="task-meta">任务 ${escapeHtml(task.task_id)} · 第 ${escapeHtml(task.attempt_no)} 次尝试</p><dl><div><dt>完成进度</dt><dd>${escapeHtml(task.completed_step_count)}/${escapeHtml(task.total_step_count)}</dd></div><div><dt>最近完成步骤</dt><dd>${escapeHtml(latest)}</dd></div><div><dt>完成时间</dt><dd>${escapeHtml(formatTime(task.finished_at))}</dd></div><div><dt>状态更新时间</dt><dd>${escapeHtml(formatTime(task.state_changed_at))}</dd></div></dl>${failure}</article>`;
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

async function submitImport(event) {
  event.preventDefault();
  const result = document.querySelector("#import-result");
  result.className = "form-result";
  if (!signedInUserId) {
    result.textContent = "请先登录管理员账号，再提交受控导入。";
    loginDialog.showModal();
    return;
  }
  const productFile = document.querySelector("#import-product-file").files[0];
  const orderFile = document.querySelector("#import-order-file").files[0];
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
function setSignedInUser(userId) { signedInUserId = userId; authAction.textContent = "退出登录"; }
function setSignedOut() { signedInUserId = null; authAction.textContent = "管理员登录"; }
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
  try { const response = await fetch("/api/v1/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ login_name: name, password }) }); const body = await response.json(); if (!response.ok) throw new Error(apiErrorMessage(response, body, "登录失败。")); result.classList.add("is-success"); result.textContent = `已登录：${body.user_id}`; setSignedInUser(body.user_id); loginDialog.close(); if (location.hash === "#tasks") refreshTaskStatus(); } catch (error) { result.textContent = error.message; }
});
refreshLoginState();

document.querySelector("#send-feedback").addEventListener("click", () => { const input = document.querySelector("#feedback-input"); const result = document.querySelector("#feedback-result"); if (!input.value.trim()) { input.focus(); result.textContent = "请先填写反馈内容。"; return; } result.textContent = "已记录本次反馈。"; input.value = ""; });
document.querySelector("#chat-history").addEventListener("click", (event) => {
  const button = event.target.closest(".feedback-vote");
  if (!button) return;
  location.hash = "feedback";
  document.querySelector("#feedback-result").textContent = `已选择“${button.dataset.vote === "helpful" ? "有帮助" : "需改进"}”；可补充具体原因。`;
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

function domainLabel(domain) { return DOMAIN_LABELS[domain] || domain || DOMAIN_UNKNOWN; }

function studioJson(path) {
  return fetch(path).then(async (response) => {
    if (response.status === 503) throw new Error("记录或定义服务未配置");
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "读取失败");
    return body;
  });
}

function studioTag(text) { return `<span class="tag">${text}</span>`; }

function studioGroupedByDomain(items) {
  const grouped = new Map();
  for (const item of items || []) {
    const key = DOMAIN_ORDER.includes(item.domain) ? item.domain : DOMAIN_UNKNOWN;
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(item);
  }
  return grouped;
}

function studioDomainSection(title, domain, cards) {
  return `<section class="domain-section"><h4 class="domain-heading">${studioTag(domainLabel(domain))} ${title}</h4>${cards.join("")}</section>`;
}

async function loadStudio() {
  const result = document.querySelector("#studio-result");
  result.textContent = "正在刷新 Studio…";
  try {
    const [platform, agents, workflows, runs] = await Promise.all([
      studioJson("/api/v1/agents/platform"),
      studioJson("/api/v1/agents"),
      studioJson("/api/v1/workflows"),
      studioJson("/api/v1/agent-runs").catch(() => null),
    ]);
    document.querySelector("#platform-state").textContent = platform.control_plane_state || "—";
    document.querySelector("#execution-state").textContent = platform.workflow_execution_state || "—";
    document.querySelector("#agent-count").textContent = platform.registered_agent_count ?? "—";
    document.querySelector("#workflow-count").textContent = platform.registered_workflow_count ?? "—";
    document.querySelector("#runtime-mode").textContent = platform.deployment_mode || "—";
    renderStudioDomains(platform.domains);
    renderStudioAgents(agents);
    renderStudioWorkflows(workflows);
    renderStudioRuns(runs);
    await renderStudioEval();
    result.textContent = "Studio 已刷新";
    result.classList.add("is-success");
  } catch (error) {
    result.textContent = error.message;
    result.classList.remove("is-success");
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
        <h3>${agent.display_name} <span class="helper-text">${agent.agent_key}@${agent.version}</span></h3>
        <p class="task-meta">${agent.description}</p>
        <p class="task-meta">${studioTag(agent.role)} ${studioTag(agent.state)} ${studioTag(domainLabel(agent.domain))} ${studioTag("只读")}
           ${agent.tool_names && agent.tool_names.length ? agent.tool_names.map((name) => studioTag(name)).join(" ") : ""}
           ${agent.can_delegate ? studioTag("可委派") : ""}</p>
      </article>`).join(""),
    )).join("");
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
        <h3>${workflow.display_name} <span class="helper-text">${workflow.workflow_key}@${workflow.version}</span></h3>
        <p class="task-meta">${workflow.description}</p>
        <p class="task-meta">${studioTag(workflow.state)} ${studioTag(workflow.execution_mode)}
           ${studioTag(domainLabel(workflow.domain))}
           ${workflow.route_intents.map((intent) => studioTag(intent)).join(" ")}</p>
        <p class="task-meta">步骤：${workflow.steps.map((step) => `${step.step_key}(${step.agent_key})`).join(" → ")}</p>
        ${workflow.state === "draft"
          ? `<div class="form-actions"><button class="secondary-button" type="button" data-publish-workflow="${workflow.workflow_key}">发布为 registered</button></div>`
          : ""}
      </article>`).join(""),
    )).join("");
  container.querySelectorAll("[data-publish-workflow]").forEach((button) =>
    button.addEventListener("click", () => publishWorkflow(button.dataset.publishWorkflow)),
  );
}

async function publishWorkflow(workflowKey) {
  const result = document.querySelector("#studio-result");
  result.classList.remove("is-success");
  result.textContent = `正在发布 ${workflowKey}…`;
  try {
    const response = await fetch(`/api/v1/workflows/${encodeURIComponent(workflowKey)}/publish`, {
      method: "POST",
      headers: { "X-CSRF-Token": csrfToken() },
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "发布失败");
    result.textContent = `${workflowKey} 已发布为 registered`;
    result.classList.add("is-success");
    await loadStudio();
  } catch (error) {
    result.textContent = error.message;
  }
}

function renderStudioRuns(runs) {
  const container = document.querySelector("#studio-run-list");
  if (runs === null) {
    container.innerHTML = '<p class="helper-text">运行记录服务未启用（QA_CORE_MULTI_AGENT_RECORDING_ENABLED + PostgreSQL）。</p>';
    return;
  }
  if (!runs.length) {
    container.innerHTML = '<p class="helper-text">暂无运行记录；发布工作流并启用多 Agent 运行时后产生。</p>';
    return;
  }
  container.innerHTML = runs.map((run) => `
    <article class="task-card" data-run-id="${run.run_id}">
      <h3>${run.workflow_key}@${run.workflow_version} <span class="helper-text">${run.answer_mode}</span></h3>
      <p class="task-meta">${studioTag(run.run_state)} 耗时 ${run.total_elapsed_ms} ms
         ${run.reason_code ? studioTag(run.reason_code) : ""}
         ${run.model_called ? studioTag("模型") : studioTag("无模型")}
         <span class="helper-text">${run.created_at || ""}</span></p>
      <p class="task-meta run-steps" style="display:none"></p>
    </article>`).join("");
  container.querySelectorAll("[data-run-id]").forEach((card) =>
    card.querySelector("h3").addEventListener("click", () => toggleRunSteps(card)),
  );
}

async function toggleRunSteps(card) {
  const holder = card.querySelector(".run-steps");
  if (holder.style.display !== "none") {
    holder.style.display = "none";
    return;
  }
  try {
    const detail = await studioJson(`/api/v1/agent-runs/${card.dataset.runId}`);
    holder.innerHTML = "步骤：" + detail.steps.map((step) =>
      `${step.step_key}(${step.agent_key}: ${step.step_state} ${step.elapsed_ms}ms${step.reason_code ? " " + step.reason_code : ""})`
    ).join(" → ");
    holder.style.display = "block";
  } catch (error) {
    holder.textContent = error.message;
    holder.style.display = "block";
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
        <h3>合成评测基线 <span class="helper-text">${baseline.contract_version}</span></h3>
        <p class="task-meta">${studioTag("路由准确 " + pct(baseline.route_accuracy))}
           ${studioTag("工具成功 " + pct(baseline.tool_success_rate))}
           ${studioTag("证据完整 " + pct(baseline.evidence_completeness))}
           ${studioTag(baseline.model_called ? "调用模型" : "无模型")}
           <span class="helper-text">共 ${baseline.case_count} 题，总耗时 ${baseline.total_elapsed_ms} ms</span></p>
        ${baseline.failed_shapes && baseline.failed_shapes.length
          ? `<p class="task-meta">未达标形态：${baseline.failed_shapes.map((item) => studioTag(item)).join(" ")}</p>`
          : ""}
      </article>`;
  } catch (error) {
    container.innerHTML = `<p class="helper-text">${error.message}</p>`;
  }
}
