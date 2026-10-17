import {conversationStorageKey} from "./presentation-mode.js";
/**
 * QA Core 模块说明：frontend/src/state/session.js
 * 模块职责：保存当前浏览器的会话工作区，不向服务端额外写入问答正文。
 * 主要流程：迁移旧单会话数据，维护多个会话窗口、当前会话和最近问答。
 * 使用边界：只写入浏览器 localStorage；不保存 Cookie、密码、令牌或连接凭据。
 */

export const CHAT_SESSION_KEY = "qa-core-chat-session-v7";
export const CHAT_STORAGE_KEY = "qa-core-chat-turns-v7";
export const CHAT_OWNER_KEY = "qa-core-chat-owner-v1";
export const CHAT_WORKSPACE_KEY = "qa-core-chat-workspace-v1";
export const MAX_SAVED_TURNS = 20;
export const MAX_SAVED_SESSIONS = 24;
export const MAX_CONVERSATION_TITLE = 80;

const SESSION_PATTERN = /^web-[a-z0-9-]{8,80}$/i;
let lastPersistenceSucceeded = true;

export function createSessionId() {
  return `web-${crypto.randomUUID()}`;
}

function nowIso() {
  return new Date().toISOString();
}

function safeTurns(value) {
  return Array.isArray(value)
    ? value.filter((turn) => turn && typeof turn === "object").slice(-MAX_SAVED_TURNS)
    : [];
}

export function conversationTitle(turns) {
  const firstQuestion = safeTurns(turns).find(
    (turn) => typeof turn.question === "string" && turn.question.trim(),
  );
  if (!firstQuestion) return "新会话";
  const title = firstQuestion.question.trim().replace(/\s+/g, " ");
  return title.length > 28 ? `${title.slice(0, 28)}…` : title;
}

export function createConversation(sessionId = createSessionId(), turns = []) {
  const timestamp = nowIso();
  const safe = safeTurns(turns);
  return {
    id: SESSION_PATTERN.test(sessionId) ? sessionId : createSessionId(),
    title: conversationTitle(safe),
    customTitle: "",
    draft: "",
    outputFormat: "auto",
    createdAt: timestamp,
    updatedAt: timestamp,
    turns: safe,
  };
}

function normalizeConversation(value) {
  if (!value || !SESSION_PATTERN.test(String(value.id || ""))) return null;
  const turns = safeTurns(value.turns);
  const validDate = (date) => typeof date === "string" && Number.isFinite(Date.parse(date));
  const createdAt = validDate(value.createdAt) ? value.createdAt : nowIso();
  const updatedAt = validDate(value.updatedAt) ? value.updatedAt : createdAt;
  const customTitle = typeof value.customTitle === "string" ? value.customTitle.trim().slice(0, MAX_CONVERSATION_TITLE) : "";
  const title = typeof value.title === "string" ? value.title.trim().slice(0, MAX_CONVERSATION_TITLE) : "";
  return {
    id: value.id,
    title: customTitle || title || conversationTitle(turns),
    customTitle,
    draft: typeof value.draft === "string" ? value.draft.slice(0, 1000) : "",
    outputFormat: ["auto", "text", "xlsx", "pdf"].includes(value.outputFormat) ? value.outputFormat : "auto",
    createdAt,
    updatedAt,
    turns,
  };
}

function migrateLegacyWorkspace() {
  let legacyId = "";
  let legacyTurns = [];
  try {
    legacyId = sessionStorage.getItem(conversationStorageKey(CHAT_SESSION_KEY)) || "";
    legacyTurns = JSON.parse(sessionStorage.getItem(conversationStorageKey(CHAT_STORAGE_KEY)) || "[]");
  } catch {
    legacyId = "";
    legacyTurns = [];
  }
  const conversation = createConversation(
    SESSION_PATTERN.test(legacyId) ? legacyId : createSessionId(),
    legacyTurns,
  );
  return { currentSessionId: conversation.id, sessions: [conversation] };
}

export function normalizeConversationWorkspace(value) {
  if (!value || !Array.isArray(value.sessions)) return null;
  const unique = new Map();
  for (const item of value.sessions) {
    const conversation = normalizeConversation(item);
    if (conversation && !unique.has(conversation.id)) unique.set(conversation.id, conversation);
  }
  const requested = String(value.currentSessionId || "");
  const ordered = [...unique.values()].sort((left, right) => String(right.updatedAt).localeCompare(String(left.updatedAt)));
  // The visible conversation must survive normalization even when an old workspace exceeds the limit.
  const selected = unique.get(requested);
  const sessions = ordered.slice(0, MAX_SAVED_SESSIONS);
  if (selected && !sessions.some(item => item.id === requested)) sessions.splice(-1, 1, selected);
  if (!sessions.length) return null;
  const currentSessionId = sessions.some((item) => item.id === requested)
    ? requested
    : sessions[0].id;
  return { currentSessionId, sessions };
}

export function persistConversationWorkspace(workspace) {
  const normalized = normalizeConversationWorkspace(workspace) || migrateLegacyWorkspace();
  try {
    localStorage.setItem(conversationStorageKey(CHAT_WORKSPACE_KEY), JSON.stringify(normalized));
    const current = normalized.sessions.find((item) => item.id === normalized.currentSessionId);
    sessionStorage.setItem(conversationStorageKey(CHAT_SESSION_KEY), normalized.currentSessionId);
    sessionStorage.setItem(conversationStorageKey(CHAT_STORAGE_KEY), JSON.stringify(current?.turns || []));
    lastPersistenceSucceeded = true;
  } catch {
    lastPersistenceSucceeded = false;
  }
  return normalized;
}

export function didLastConversationPersistenceSucceed() {
  return lastPersistenceSucceeded;
}

/** Existing sessions are available only to the verified account that owns them. */
export function bindConversationOwner(userId) {
  try {
    const owner = localStorage.getItem(conversationStorageKey(CHAT_OWNER_KEY));
    if (owner && owner !== userId) clearConversationWorkspace();
    localStorage.setItem(conversationStorageKey(CHAT_OWNER_KEY), userId);
  } catch { /* Storage can be disabled; the in-memory workspace still works. */ }
}

/** 退出或认证失效时删除本机问答正文，避免下一账号看到上一会话内容。 */
export function clearConversationWorkspace() {
  try {
    localStorage.removeItem(conversationStorageKey(CHAT_WORKSPACE_KEY));
    localStorage.removeItem(conversationStorageKey(CHAT_OWNER_KEY));
    sessionStorage.removeItem(conversationStorageKey(CHAT_SESSION_KEY));
    sessionStorage.removeItem(conversationStorageKey(CHAT_STORAGE_KEY));
    lastPersistenceSucceeded = true;
    return true;
  } catch {
    lastPersistenceSucceeded = false;
    return false;
  }
}

export function loadConversationWorkspace() {
  try {
    const saved = JSON.parse(localStorage.getItem(conversationStorageKey(CHAT_WORKSPACE_KEY)) || "null");
    const normalized = normalizeConversationWorkspace(saved);
    if (normalized) return persistConversationWorkspace(recoverInterruptedTurns(normalized));
  } catch {
    /* 旧值损坏时从单会话数据安全迁移。 */
  }
  return persistConversationWorkspace(recoverInterruptedTurns(migrateLegacyWorkspace()));
}

/** 页面重载后没有原来的流连接；保留问题并恢复可重试状态。 */
function recoverInterruptedTurns(workspace) {
  return {
    ...workspace,
    sessions: workspace.sessions.map((session) => ({
      ...session,
      turns: session.turns.map((turn) => turn.status === "pending" ? {
        ...turn,
        status: "error",
        answer: "页面已重新载入，回答中断。",
        answerMode: "error",
        sources: [],
        streamStatus: "",
      } : turn),
    })),
  };
}

export function loadSessionId() {
  return loadConversationWorkspace().currentSessionId;
}

export function persistSessionId(sessionId) {
  const workspace = loadConversationWorkspace();
  if (!SESSION_PATTERN.test(sessionId)) return workspace.currentSessionId;
  if (!workspace.sessions.some((item) => item.id === sessionId)) {
    workspace.sessions.unshift(createConversation(sessionId));
  }
  workspace.currentSessionId = sessionId;
  persistConversationWorkspace(workspace);
  return sessionId;
}

export function loadTurns() {
  const workspace = loadConversationWorkspace();
  return workspace.sessions.find((item) => item.id === workspace.currentSessionId)?.turns || [];
}

export function persistTurns(turns) {
  const workspace = loadConversationWorkspace();
  const current = workspace.sessions.find((item) => item.id === workspace.currentSessionId);
  if (current) {
    current.turns = safeTurns(turns);
    if (!current.customTitle && current.title === "新会话") current.title = conversationTitle(current.turns);
    current.updatedAt = nowIso();
  }
  persistConversationWorkspace(workspace);
}

export function formatClock(date = new Date()) {
  return date.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false });
}

export function formatConversationTime(value) {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "刚刚";
  const today = new Date();
  if (parsed.toDateString() === today.toDateString()) {
    return parsed.toLocaleTimeString("zh-CN", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  }
  return parsed.toLocaleDateString("zh-CN", { month: "2-digit", day: "2-digit" });
}

export function formatTime(value) {
  if (!value) return "尚未完成";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? "时间不可用"
    : parsed.toLocaleString("zh-CN", { hour12: false });
}
