/**
 * QA Core 模块说明：frontend/src/api/client.js
 * 模块职责：集中封装前端到后端 API 的受控请求契约。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
/**
 * 受控 API 客户端：统一 CSRF、错误映射、流式事件解析与鉴权失效处理。
 *
 * 规则：
 * - 只访问同源 /api/v1/*，不携带第三方地址；
 * - 所有写操作带 X-CSRF-Token（取自 qa_core_csrf Cookie）；
 * - 错误信息保留服务端 detail 与请求编号，便于负责人对照日志；
 * - 401 统一交由注册的处理器（弹出登录）处理，不在各调用点重复判断。
 */

import { isReadinessReport } from "../state/readiness.js";
import { officeFilename, validateOfficeBlob } from "../state/office-documents.js";
// 展示适配器只在用户明确开启时处理业务请求；真实请求仍走原链路。
let presentationProvider=null,presentationActive=()=>false;
export function registerPresentationProvider(provider,active=()=>true){presentationProvider=provider;presentationActive=active;}
async function presentationRequest(path,options){return presentationProvider?await presentationProvider(path,options):null;}
const CSRF_COOKIE = "qa_core_csrf";
const CSRF_HEADER = "X-CSRF-Token";

let authenticationHandler = () => {};
let authenticationRevision = 0;

export function advanceAuthenticationRevision() { authenticationRevision += 1; }

export function onAuthenticationRequired(handler) {
  authenticationHandler = handler;
}

export function csrfToken() {
  const match = document.cookie
    .split("; ")
    .find((item) => item.startsWith(`${CSRF_COOKIE}=`));
  return match ? match.split("=").slice(1).join("=") : "";
}

export class ApiError extends Error {
  constructor(message, { status = 0, requestId = "", detail = "", code = "" } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.requestId = requestId;
    this.detail = detail;
    this.code = code;
  }
}

/** 组合服务端 detail 与请求编号，保持与既有前端一致的措辞。 */
export function apiErrorMessage(response, body, fallback) {
  const detail = typeof body?.detail === "string" ? body.detail : fallback;
  const requestId = body?.request_id || response?.headers?.get("X-Request-ID") || "";
  return requestId ? `${detail}（请求编号：${requestId}）` : detail;
}

async function readJson(response) {
  if (response.status === 204) return null;
  try {
    return await response.json();
  } catch (error) {
    if (error.name === "AbortError") throw error;
    if (!response.ok) return {};
    throw new ApiError("服务返回格式异常，请刷新后重试。", { status: response.status });
  }
}

function handleStatus(response, revision) {
  if (response.status === 401 && revision === authenticationRevision) authenticationHandler();
}

/** Covers both connection and response body; a stalled body must not lock a form. */
async function withRequestScope(operation, { signal, timeoutMs = 15000, timeoutMessage = "请求超时，读取失败，请重试。" } = {}) {
  const controller = new AbortController();
  let timer;
  let abortListener;
  const interrupted = new Promise((_, reject) => {
    abortListener = () => {
      controller.abort();
      reject(new DOMException("请求已取消", "AbortError"));
    };
    if (signal?.aborted) { abortListener(); return; }
    signal?.addEventListener("abort", abortListener, { once: true });
    timer = setTimeout(() => {
      controller.abort();
      reject(new ApiError(timeoutMessage));
    }, timeoutMs);
  });
  try {
    return await Promise.race([operation(controller.signal), interrupted]);
  } catch (error) {
    if (error instanceof ApiError || error.name === "AbortError") throw error;
    throw new ApiError("无法连接本机服务，请确认服务正在运行后重试。");
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", abortListener);
  }
}

/** Same-origin requests preserve CSRF and do not automatically retry mutations. */
export async function request(path, options = {}) {
  const revision = authenticationRevision;
  if(presentationProvider && presentationActive()) {
    const demo=await presentationRequest(path,options);
    if(revision!==authenticationRevision)throw new DOMException("登录状态已变化","AbortError");
    if(demo?.handled){if(options.signal?.aborted)throw new DOMException("请求已取消","AbortError");return demo.value;}
  }
  const {
    method = "GET", body, csrf = method !== "GET",
    fallback = "请求失败，请重试。", signal,
    authenticateOnFailure = true, timeoutMs = method === "GET" ? 15000 : 60000,
    readinessProbe = false, idempotencyKey = '',
  } = options;

  const headers = {};
  if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey;
  let payload;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  if (csrf) {
    const token = csrfToken();
    if (token) headers[CSRF_HEADER] = token;
  }
  return withRequestScope(async (requestSignal) => {
    const response = await fetch(path, { method, headers, body: payload, signal: requestSignal });
    if (authenticateOnFailure) handleStatus(response, revision);
    const parsed = await readJson(response);
    if (readinessProbe && response.status === 503 && parsed?.status === "not_ready" && isReadinessReport(parsed)) return parsed;
    if (!response.ok) {
      throw new ApiError(apiErrorMessage(response, parsed, fallback), {
        status: response.status,
        requestId: parsed?.request_id || response.headers.get("X-Request-ID") || "",
        detail: typeof parsed?.detail === "string" ? parsed.detail : "",
      });
    }
    return parsed;
  }, { signal, timeoutMs, timeoutMessage: method === "GET" ? "请求超时，读取失败，请重试。" : "请求超时，提交结果未确认。请先查看任务或版本记录。" });
}

export function consumeChatEventFrames(frames, onEvent) {
  let completed = null;
  for (const frame of frames) {
    if (!frame.trim()) continue;
    const event = (frame.match(/^event:\s*(.+)$/m) || [])[1] || "message";
    const lines = frame.split("\n").filter((line) => line.startsWith("data:"));
    if (!lines.length) continue; // SSE comments/heartbeats carry no business event.
    const raw = lines.map((line) => line.slice(5).replace(/^ /, "")).join("\n");
    let payload;
    try { payload = JSON.parse(raw); }
    catch { throw new ApiError("服务返回了无效的流式响应。"); }
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) throw new ApiError("服务返回了无效的流式响应。");
    onEvent(event, payload);
    if (event === "complete") return { cancelled: false, completed: payload };
    if (event === "cancelled") return { cancelled: true, completed: null };
    if (event === "error") throw new ApiError(payload.detail || "回答失败，请重试。");
  }
  return { cancelled: false, completed };
}

export async function readChatEventStream(response, onEvent) {
  if (!response.body || typeof response.body.getReader !== "function") {
    const parsed = consumeChatEventFrames((await response.text()).replace(/\r\n/g, "\n").split("\n\n"), onEvent);
    if (parsed.cancelled) return { cancelled: true };
    if (!parsed.completed) throw new ApiError("服务未返回完整结果，请重试。", { code: "CHAT_STREAM_UNSUPPORTED" });
    return { completed: parsed.completed };
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
      // Normalize after concatenation so CRLF split across chunks is handled.
      buffer = buffer.replace(/\r\n/g, "\n");
      const frames = buffer.split("\n\n");
      buffer = frames.pop() || "";
      if (done && buffer.trim()) frames.push(buffer);
      const parsed = consumeChatEventFrames(frames, onEvent);
      if (parsed.cancelled) return { cancelled: true };
      if (parsed.completed) return { completed: parsed.completed };
      if (done) throw new ApiError("服务未返回完整结果，请重试。");
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export async function streamChat({ question, sessionId, clientTurnId, outputFormat = "text", signal, onEvent, timeoutMs = 120000 }) {
  const demo=presentationProvider && presentationActive()?await presentationRequest('/api/v1/chat/stream',{method:'POST',body:{question,session_id:sessionId,client_turn_id:clientTurnId}}):null;
  if(demo?.handled){if(signal?.aborted)throw new DOMException("请求已取消","AbortError");onEvent?.('accepted',{});onEvent?.('complete',demo.value);return {cancelled:false,completed:demo.value};}
  const revision = authenticationRevision;
  const headers = { "Content-Type": "application/json" };
  const token = csrfToken();
  if (token) headers[CSRF_HEADER] = token;
  return withRequestScope(async (requestSignal) => {
    const response = await fetch("/api/v1/chat/stream", {
      method: "POST", headers, signal: requestSignal,
      body: JSON.stringify({ question, session_id: sessionId, client_turn_id: clientTurnId, ...(outputFormat !== "text" ? { output_format: outputFormat } : {}) }),
    });
    if (!response.ok) {
      handleStatus(response, revision);
      const body = await readJson(response);
      throw new ApiError(apiErrorMessage(response, body, "回答失败，请重试。"), { status: response.status });
    }
    return readChatEventStream(response, onEvent);
  }, { signal, timeoutMs, timeoutMessage: "请求超时，回答未完成，请重试。" });
}

export async function downloadOfficeFile(documentId, format, { signal, timeoutMs = 60000 } = {}) {
  const revision = authenticationRevision;
  const headers = { "Content-Type": "application/json" };
  const token = csrfToken();
  if (token) headers[CSRF_HEADER] = token;
  return withRequestScope(async requestSignal => {
    const response = await fetch("/api/v1/chat/documents/" + encodeURIComponent(documentId) + "/download", {
      method: "POST", headers, body: JSON.stringify({ format }), signal: requestSignal,
    });
    handleStatus(response, revision);
    if (!response.ok) {
      const body = await readJson(response);
      throw new ApiError(apiErrorMessage(response, body, "文件下载失败，请重试。"), { status: response.status });
    }
    const blob = await response.blob();
    if (revision !== authenticationRevision || requestSignal.aborted) throw new DOMException("身份已改变", "AbortError");
    try { await validateOfficeBlob(blob, format); }
    catch (error) { throw new ApiError(error.message); }
    if (revision !== authenticationRevision || requestSignal.aborted) throw new DOMException("身份已改变", "AbortError");
    return { blob, filename: officeFilename(response.headers.get("Content-Disposition"), format) };
  }, { signal, timeoutMs, timeoutMessage: "文件下载超时，请重试。" });
}

/* —— 领域端点：与后端路由一一对应 —— */

export const api = {
  // 认证
  me: () => request("/api/v1/auth/me", { fallback: "登录状态读取失败。", authenticateOnFailure: false }),
  login: (loginName, password) =>
    request("/api/v1/auth/login", {
      method: "POST",
      csrf: false,
      authenticateOnFailure: false,
      body: { login_name: loginName, password },
      fallback: "登录失败。",
    }),
  registrationStatus: () =>
    request("/api/v1/auth/registration/status", {
      fallback: "注册状态读取失败。",
      authenticateOnFailure: false,
    }),
  sendRegistrationCode: (email) =>
    request("/api/v1/auth/registration/code", {
      method: "POST",
      body: { email },
      fallback: "验证码发送失败。",
      authenticateOnFailure: false,
    }),
  registerAccount: (payload) =>
    // 原邮箱验证码接口：request("/api/v1/auth/registration", {
    request("/api/v1/auth/accounts", {
      method: "POST",
      body: payload,
      fallback: "账号注册失败。",
      authenticateOnFailure: false,
    }),
  personalHistory: () => request('/api/v1/auth/history', { fallback: '账号历史读取失败，请重试。' }),
  savePersonalHistory: payload => request('/api/v1/auth/history', { method: 'PUT', body: payload, fallback: '历史保存失败，请保留当前页面并导出备份。' }),
  adminAccounts: () => request('/api/v1/admin/accounts', { fallback: '账号列表读取失败。' }),
  updateAccountAccess: (id, payload) => request('/api/v1/admin/accounts/' + encodeURIComponent(id), { method: 'PATCH', body: payload, fallback: '账号权限保存失败。' }),
  logout: () => request("/api/v1/auth/logout", { method: "POST", fallback: "退出登录失败。" }),
  accountProfile: () =>
    request("/api/v1/auth/profile", { fallback: "账号资料读取失败。" }),
  updateAccountPreferences: (payload) =>
    request("/api/v1/auth/profile/preferences", {
      method: "PUT",
      body: payload,
      fallback: "个人偏好保存失败。",
    }),

  // 问答与上下文
  cancelStream: (turnId) =>
    request(`/api/v1/chat/streams/${encodeURIComponent(turnId)}/cancel`, {
      method: "POST",
      fallback: "停止请求未能送达服务端。",
    }),
  clearMemory: (sessionId) =>
    request(`/api/v1/chat/sessions/${encodeURIComponent(sessionId)}/memory`, {
      method: "DELETE",
      fallback: "无法清除本次上下文。",
    }),

  // 商品目录
  products: (keyword) =>
    request(`/api/v1/products?keyword=${encodeURIComponent(keyword)}`, {
      fallback: "商品查询失败，请重试。",
    }),
  catalogConfig: () => request('/api/v1/catalog/config', { fallback: '商品目录配置读取失败。' }),
  catalogRevision: () => request('/api/v1/catalog/revision',{fallback:'目录版本读取失败。'}),
  catalogProducts: (keyword = '', options = {}) => request('/api/v1/products?' + new URLSearchParams({keyword, ...options}), {fallback:'商品查询失败。'}),
  catalogProduct: key => request('/api/v1/products/' + encodeURIComponent(key), {fallback:'商品详情读取失败。'}),
  createProduct: (body, idempotencyKey) => request('/api/v1/products', {method:'POST',body,idempotencyKey,fallback:'商品新增失败。'}),
  editProduct: (key, body, idempotencyKey) => request('/api/v1/products/' + encodeURIComponent(key), {method:'PATCH',body,idempotencyKey,fallback:'商品保存失败。'}),
  catalogImports: (taskId = '') => request('/api/v1/catalog/imports' + (taskId?'?'+new URLSearchParams({task_id:taskId}):''), {fallback:'商品导入记录读取失败。'}),

  // 知识库
  knowledgeBases: (limit = 20, options = {}) =>
    request("/api/v1/knowledge-bases?" + new URLSearchParams({limit, ...options}), { fallback: "知识库版本读取失败。" }),
  checkKnowledgeDuplicates: (payload) =>
    request("/api/v1/knowledge-bases/duplicates", {
      method: "POST",
      body: payload,
      fallback: "资料去重检查失败。",
    }),
  publishKnowledge: (payload) =>
    request("/api/v1/knowledge-bases", {
      method: "POST",
      body: payload,
      fallback: "知识库发布失败。",
    }),
  retryKnowledgeCache: () => request("/api/v1/knowledge-bases/cache-cleanup", { method: "POST", fallback: "缓存维护失败，请重试。" }),
  previewKnowledgeFile: (file) => {
    const data = new FormData(); data.append("file", file);
    return request("/api/v1/knowledge-bases/file-preview", {method: "POST", body: data, fallback: "资料文件解析失败。"});
  },

  // 数据导入
  importCapabilities: () =>
    request("/api/v1/imports/capabilities", { fallback: "导入类型读取失败。" }),
  externalCapabilities: () => request('/api/v1/external/capabilities',{fallback:'外部系统目录读取失败。'}),
  externalConnections: () => request('/api/v1/external/connections',{fallback:'外部连接状态读取失败。'}),
  createExternalConnection: body => request('/api/v1/external/connections',{method:'POST',body,fallback:'连接配置保存失败。'}),
  testExternalConnection: id => request('/api/v1/external/connections/'+encodeURIComponent(id)+'/test',{method:'POST',fallback:'连接测试失败。'}),
  syncExternalConnection: id => request('/api/v1/external/connections/'+encodeURIComponent(id)+'/sync',{method:'POST',fallback:'同步提交失败。'}),
  externalDemoVersion: (id,version) => request('/api/v1/external/connections/'+encodeURIComponent(id)+'/demo-version?'+new URLSearchParams({version}),{method:'PUT',fallback:'演示版本切换失败。'}),
  externalHistory: id => request('/api/v1/external/connections/'+encodeURIComponent(id)+'/history',{fallback:'同步记录读取失败。'}),
  importConnectorDrafts: (limit = 20) =>
    request(`/api/v1/imports/connector-drafts?limit=${limit}`, {
      fallback: "连接草稿读取失败。",
    }),
  createImportConnectorDraft: (payload) =>
    request("/api/v1/imports/connector-drafts", {
      method: "POST",
      body: payload,
      fallback: "连接草稿无法保存。",
    }),
  previewImport: (formData) =>
    request("/api/v1/imports/preview", {
      method: "POST",
      body: formData,
      fallback: "导入预检失败。",
    }),
  submitImport: (formData) =>
    request("/api/v1/imports", { method: "POST", body: formData, fallback: "导入提交失败。" }),
  importTasks: (limit = 20, options = {}) =>
    request("/api/v1/imports/tasks?" + new URLSearchParams({limit, ...options}), { fallback: "任务状态读取失败。" }),
  importTaskAction: (taskId, action) =>
    request(`/api/v1/imports/tasks/${encodeURIComponent(taskId)}/${action}`, {
      method: "POST",
      fallback: "任务操作失败。",
    }),

  // 系统状态与指标
  readiness: () => request("/api/v1/health/ready", { fallback: "健康检查失败。", readinessProbe: true }),
  systemStatus: () => request("/api/v1/system/status", { fallback: "系统状态读取失败。" }),
  apiMetrics: () => request("/api/v1/system/metrics/api", { fallback: "API 指标读取失败。" }),
  importMetrics: () =>
    request("/api/v1/system/metrics/imports", { fallback: "导入指标读取失败。" }),
  aiMetrics: () => request("/api/v1/system/metrics/ai", { fallback: "AI 指标读取失败。" }),
  cacheObservability: () => request("/api/v1/admin/observability/cache", { fallback: "缓存状态读取失败。" }),

  // 智能体中心
  platform: () => request("/api/v1/agents/platform", { fallback: "平台状态读取失败。" }),
  agents: () => request("/api/v1/agents", { fallback: "智能体目录读取失败。" }),
  agentVersions: (agentKey) =>
    request(`/api/v1/agents/${encodeURIComponent(agentKey)}/versions`, {
      fallback: "版本记录读取失败。",
    }),
  validateAgentDraft: (agentKey, payload) =>
    request(`/api/v1/agents/${encodeURIComponent(agentKey)}/validate`, {
      method: "POST",
      body: payload,
      fallback: "校验失败",
    }),
  createAgentDraft: (agentKey, payload) =>
    request(`/api/v1/agents/${encodeURIComponent(agentKey)}/drafts`, {
      method: "POST",
      body: payload,
      fallback: "创建草稿失败",
    }),
  agentReleaseBaseline: (agentKey, payload) =>
    request(`/api/v1/agents/${encodeURIComponent(agentKey)}/release-baseline`, {
      method: "POST",
      body: payload,
      fallback: "稳定基线登记失败",
    }),
  agentReleaseCandidate: (agentKey, payload) =>
    request(`/api/v1/agents/${encodeURIComponent(agentKey)}/release-candidates`, {
      method: "POST",
      body: payload,
      fallback: "发布候选创建失败",
    }),

  workflows: () => request("/api/v1/workflows", { fallback: "工作流目录读取失败。" }),
  workflowVersions: (workflowKey) =>
    request(`/api/v1/workflows/${encodeURIComponent(workflowKey)}/versions`, {
      fallback: "版本记录读取失败。",
    }),
  workflowDiff: (workflowKey, fromVersion, toVersion) =>
    request(
      `/api/v1/workflows/${encodeURIComponent(workflowKey)}/diff?from_version=${encodeURIComponent(
        fromVersion,
      )}&to_version=${encodeURIComponent(toVersion)}`,
      { fallback: "版本差异读取失败。" },
    ),
  validateWorkflowDraft: (workflowKey, payload) =>
    request(`/api/v1/workflows/${encodeURIComponent(workflowKey)}/validate`, {
      method: "POST",
      body: payload,
      fallback: "校验失败",
    }),
  createWorkflowDraft: (workflowKey, payload) =>
    request(`/api/v1/workflows/${encodeURIComponent(workflowKey)}/drafts`, {
      method: "POST",
      body: payload,
      fallback: "创建草稿失败",
    }),
  workflowReleaseBaseline: (workflowKey, payload) =>
    request(`/api/v1/workflows/${encodeURIComponent(workflowKey)}/release-baseline`, {
      method: "POST",
      body: payload,
      fallback: "稳定基线登记失败",
    }),
  workflowReleaseCandidate: (workflowKey, payload) =>
    request(`/api/v1/workflows/${encodeURIComponent(workflowKey)}/release-candidates`, {
      method: "POST",
      body: payload,
      fallback: "发布候选创建失败",
    }),

  releases: () => request("/api/v1/releases", { fallback: "发布记录读取失败。" }),
  releaseAction: (releaseId, action, body) =>
    request(`/api/v1/releases/${encodeURIComponent(releaseId)}/${encodeURIComponent(action)}`, {
      method: "POST",
      body,
      fallback: "发布治理操作失败",
    }),

  agentRuns: () => request("/api/v1/agent-runs", { fallback: "运行记录读取失败。" }),
  agentRun: (runId) =>
    request(`/api/v1/agent-runs/${encodeURIComponent(runId)}`, { fallback: "运行详情读取失败。" }),
  evalBaseline: () =>
    request("/api/v1/agents/eval-baseline", { fallback: "评测基线读取失败。" }),

  // 反馈
  feedback: (payload) =>
    request("/api/v1/feedback", { method: "POST", body: payload, fallback: "反馈提交失败。" }),
  feedbackQueue: (status = "") => request("/api/v1/admin/feedback" + (status ? "?status=" + encodeURIComponent(status) : ""), {fallback: "反馈队列读取失败。"}),
  updateFeedback: (id, payload) => request("/api/v1/admin/feedback/" + encodeURIComponent(id), {method: "PATCH", body: payload, fallback: "反馈状态更新失败。"}),
};
