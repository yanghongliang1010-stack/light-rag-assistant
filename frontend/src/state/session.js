/**
 * QA Core 模块说明：frontend/src/state/session.js
 * 模块职责：承载运营控制台的应用装配、状态或样式逻辑。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
/** 会话级持久化：仅保存本页会话标识与最近若干轮问答，不含业务正文之外的任何凭据。 */

export const CHAT_SESSION_KEY = "qa-core-chat-session-v7";
export const CHAT_STORAGE_KEY = "qa-core-chat-turns-v7";
export const MAX_SAVED_TURNS = 20;

const SESSION_PATTERN = /^web-[a-z0-9-]{8,80}$/i;

export function createSessionId() {
  return `web-${crypto.randomUUID()}`;
}

export function loadSessionId() {
  try {
    const saved = sessionStorage.getItem(CHAT_SESSION_KEY);
    if (saved && SESSION_PATTERN.test(saved)) return saved;
    const created = createSessionId();
    sessionStorage.setItem(CHAT_SESSION_KEY, created);
    return created;
  } catch {
    return createSessionId();
  }
}

export function persistSessionId(sessionId) {
  try {
    sessionStorage.setItem(CHAT_SESSION_KEY, sessionId);
  } catch {
    /* 浏览器禁用会话存储时，会话仍可在本页内继续。 */
  }
}

export function loadTurns() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(CHAT_STORAGE_KEY) || "[]");
    return Array.isArray(saved) ? saved.slice(-MAX_SAVED_TURNS) : [];
  } catch {
    return [];
  }
}

export function persistTurns(turns) {
  try {
    sessionStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify(turns.slice(-MAX_SAVED_TURNS)));
  } catch {
    /* 同上：存储不可用时不影响问答。 */
  }
}

export function formatClock(date = new Date()) {
  return date.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false });
}

export function formatTime(value) {
  if (!value) return "尚未完成";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "时间不可用" : parsed.toLocaleString("zh-CN", { hour12: false });
}
