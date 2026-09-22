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

const CSRF_COOKIE = "qa_core_csrf";
const CSRF_HEADER = "X-CSRF-Token";

let authenticationHandler = () => {};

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
  constructor(message, { status = 0, requestId = "", detail = "" } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.requestId = requestId;
    this.detail = detail;
  }
}

/** 组合服务端 detail 与请求编号，保持与既有前端一致的措辞。 */
export function apiErrorMessage(response, body, fallback) {
  const detail = typeof body?.detail === "string" ? body.detail : fallback;
  const requestId = body?.request_id || response?.headers?.get("X-Request-ID") || "";
  return requestId ? `${detail}（请求编号：${requestId}）` : detail;
}

async function readJson(response) {
  try {
    return await response.json();
  } catch {
    return {};
  }
}

function handleStatus(response) {
  if (response.status === 401) authenticationHandler();
}

/**
 * 统一请求入口。
 * @param {string} path 以 /api/v1 开头的同源路径
 * @param {object} [options]
 * @param {string} [options.method]
 * @param {object|FormData} [options.body]
 * @param {boolean} [options.csrf] 是否附带 CSRF（写操作）
 * @param {string} [options.fallback] 错误兜底文案
 * @param {AbortSignal} [options.signal]
 * @param {boolean} [options.allow503] 503 视为“未配置”而非错误
 */
export async function request(path, options = {}) {
  const {
    method = "GET",
    body,
    csrf = method !== "GET",
    fallback = "请求暂时不可用。",
    signal,
    allow503 = false,
  } = options;
  const headers = {};
  let payload;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  if (csrf) {
    const token = csrfToken();
    if (token) headers[CSRF_HEADER] = token;
  }

  let response;
  try {
    response = await fetch(path, { method, headers, body: payload, signal });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError("无法连接本机服务，请确认服务正在运行。", { status: 0 });
  }

  handleStatus(response);
  const parsed = await readJson(response);
  if (allow503 && response.status === 503) {
    throw new ApiError(parsed?.detail || "记录或定义服务未配置", { status: 503 });
  }
  if (!response.ok) {
    throw new ApiError(apiErrorMessage(response, parsed, fallback), {
      status: response.status,
      requestId: parsed?.request_id || response.headers.get("X-Request-ID") || "",
      detail: typeof parsed?.detail === "string" ? parsed.detail : "",
    });
  }
  return parsed;
}

/* —— SSE：事件解析与既有实现保持同一协议 —— */

export function consumeChatEventFrames(frames, onEvent) {
  let completed = null;
  for (const frame of frames) {
    if (!frame.trim()) continue;
    const event = (frame.match(/^event:\s*(.+)$/m) || [])[1] || "message";
    const raw = (frame.match(/^data:\s*(.+)$/m) || [])[1] || "{}";
    let payload;
    try {
      payload = JSON.parse(raw);
    } catch {
      throw new ApiError("服务返回了无效的流式响应。");
    }
    onEvent(event, payload);
    if (event === "complete") completed = payload;
    if (event === "cancelled") return { cancelled: true, completed: null };
    if (event === "error") {
      throw new ApiError(payload.detail || "问答服务暂时不可用。");
    }
  }
  return { cancelled: false, completed };
}

export async function readChatEventStream(response, onEvent) {
  if (!response.body || typeof response.body.getReader !== "function") {
    const parsed = consumeChatEventFrames(
      (await response.text()).replace(/\r\n/g, "\n").split("\n\n"),
      onEvent,
    );
    if (parsed.cancelled) return { cancelled: true };
    if (!parsed.completed) throw new ApiError("CHAT_STREAM_UNSUPPORTED");
    return { completed: parsed.completed };
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let completed = null;
  for (;;) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    const frames = buffer.replace(/\r\n/g, "\n").split("\n\n");
    buffer = frames.pop() || "";
    const parsed = consumeChatEventFrames(frames, onEvent);
    if (parsed.cancelled) return { cancelled: true };
    if (parsed.completed) completed = parsed.completed;
    if (done) break;
  }
  if (!completed) throw new ApiError("服务未返回完整结果，请重试。");
  return { completed };
}

/** 发起一次流式问答；返回 { cancelled, completed } 或抛出 ApiError。 */
export async function streamChat({ question, sessionId, clientTurnId, signal, onEvent }) {
  const response = await fetch("/api/v1/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    signal,
    body: JSON.stringify({
      question,
      session_id: sessionId,
      client_turn_id: clientTurnId,
    }),
  });
  if (!response.ok) {
    handleStatus(response);
    const body = await readJson(response);
    throw new ApiError(apiErrorMessage(response, body, "问答接口暂时不可用。"), {
      status: response.status,
    });
  }
  return readChatEventStream(response, onEvent);
}

/* —— 领域端点：与后端路由一一对应 —— */

export const api = {
  // 认证
  me: () => request("/api/v1/auth/me", { fallback: "登录状态暂时不可用。" }),
  login: (loginName, password) =>
    request("/api/v1/auth/login", {
      method: "POST",
      csrf: false,
      body: { login_name: loginName, password },
      fallback: "登录失败。",
    }),
  logout: () => request("/api/v1/auth/logout", { method: "POST", fallback: "退出登录失败。" }),
  accountProfile: () =>
    request("/api/v1/auth/profile", { fallback: "个人中心资料暂时不可用。" }),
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
      fallback: "商品目录暂时不可用。",
    }),

  // 知识库
  knowledgeBases: (limit = 20) =>
    request(`/api/v1/knowledge-bases?limit=${limit}`, { fallback: "知识库版本暂时不可用。" }),
  checkKnowledgeDuplicates: (payload) =>
    request("/api/v1/knowledge-bases/duplicates", {
      method: "POST",
      body: payload,
      fallback: "资料去重检查暂时不可用。",
    }),
  publishKnowledge: (payload) =>
    request("/api/v1/knowledge-bases", {
      method: "POST",
      body: payload,
      fallback: "知识库发布暂时不可用。",
    }),

  // 数据导入
  importCapabilities: () =>
    request("/api/v1/imports/capabilities", { fallback: "导入入口目录暂时不可用。" }),
  importConnectorDrafts: (limit = 20) =>
    request(`/api/v1/imports/connector-drafts?limit=${limit}`, {
      fallback: "连接草稿暂时不可用。",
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
      fallback: "导入预检暂时不可用。",
    }),
  submitImport: (formData) =>
    request("/api/v1/imports", { method: "POST", body: formData, fallback: "导入提交暂时不可用。" }),
  importTasks: (limit = 20) =>
    request(`/api/v1/imports/tasks?limit=${limit}`, { fallback: "任务状态暂时不可用。" }),
  importTaskAction: (taskId, action) =>
    request(`/api/v1/imports/tasks/${encodeURIComponent(taskId)}/${action}`, {
      method: "POST",
      fallback: "任务操作暂时不可用。",
    }),

  // 系统状态与指标
  readiness: () => request("/api/v1/health/ready", { fallback: "健康检查暂时不可用。" }),
  systemStatus: () => request("/api/v1/system/status", { fallback: "系统状态暂时不可用。" }),
  apiMetrics: () => request("/api/v1/system/metrics/api", { fallback: "API 指标暂时不可用。" }),
  importMetrics: () =>
    request("/api/v1/system/metrics/imports", { fallback: "导入指标暂时不可用。" }),
  aiMetrics: () => request("/api/v1/system/metrics/ai", { fallback: "AI 指标暂时不可用。" }),

  // 智能体中心
  platform: () => request("/api/v1/agents/platform", { fallback: "平台状态暂时不可用。" }),
  agents: () => request("/api/v1/agents", { fallback: "Agent 目录暂时不可用。" }),
  agentVersions: (agentKey) =>
    request(`/api/v1/agents/${encodeURIComponent(agentKey)}/versions`, {
      fallback: "版本记录暂时不可用。",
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

  workflows: () => request("/api/v1/workflows", { fallback: "工作流定义暂时不可用。" }),
  workflowVersions: (workflowKey) =>
    request(`/api/v1/workflows/${encodeURIComponent(workflowKey)}/versions`, {
      fallback: "版本记录暂时不可用。",
    }),
  workflowDiff: (workflowKey, fromVersion, toVersion) =>
    request(
      `/api/v1/workflows/${encodeURIComponent(workflowKey)}/diff?from_version=${encodeURIComponent(
        fromVersion,
      )}&to_version=${encodeURIComponent(toVersion)}`,
      { fallback: "版本差异暂时不可用。" },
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

  releases: () => request("/api/v1/releases", { fallback: "发布治理暂时不可用。", allow503: true }),
  releaseAction: (releaseId, action, body) =>
    request(`/api/v1/releases/${encodeURIComponent(releaseId)}/${encodeURIComponent(action)}`, {
      method: "POST",
      body,
      fallback: "发布治理操作失败",
    }),

  agentRuns: () => request("/api/v1/agent-runs", { fallback: "运行记录暂时不可用。" }),
  agentRun: (runId) =>
    request(`/api/v1/agent-runs/${encodeURIComponent(runId)}`, { fallback: "运行详情暂时不可用。" }),
  evalBaseline: () =>
    request("/api/v1/agents/eval-baseline", { fallback: "评测基线暂时不可用。" }),

  // 反馈
  feedback: (payload) =>
    request("/api/v1/feedback", { method: "POST", body: payload, fallback: "反馈提交失败。" }),
};
