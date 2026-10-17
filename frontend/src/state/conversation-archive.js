import { createConversation, normalizeConversationWorkspace, MAX_SAVED_SESSIONS, MAX_SAVED_TURNS } from "./session.js";

const MAX_BYTES = 2_000_000;
function snapshot(turn) {
  if (!turn || typeof turn.question !== "string" || typeof turn.answer !== "string"
    || turn.question.length > 1000 || turn.answer.length > 120000) throw new Error("会话备份内容格式或容量无效。");
  return {id: crypto.randomUUID(), question: turn.question, answer: turn.answer,
    status: turn.status === "complete" ? "complete" : "cancelled",
    createdAt: typeof turn.createdAt === "string" && Number.isFinite(Date.parse(turn.createdAt)) ? turn.createdAt : new Date().toISOString(),
    sources: [], outputFormat: "text", feedbackSubmitted: false};
}

export function exportConversationArchive(workspace, owner) {
  if (!owner) throw new Error("请先登录。");
  const clean = normalizeConversationWorkspace(workspace);
  if (!clean) throw new Error("没有可导出的会话。");
  const body = {format: "qa-core-conversations-v1", owner, exportedAt: new Date().toISOString(),
    sessions: clean.sessions.map(item => ({title: item.customTitle || item.title, turns: item.turns.map(snapshot)}))};
  const text = JSON.stringify(body, null, 2);
  if (new TextEncoder().encode(text).length > MAX_BYTES) throw new Error("会话备份超过 2 MB，请先减少记录。");
  return text;
}

export function importConversationArchive(text, owner, current) {
  if (!owner || new TextEncoder().encode(text).length > MAX_BYTES) throw new Error("会话备份超过容量或尚未登录。");
  let body;
  try { body = JSON.parse(text); } catch { throw new Error("请选择有效的会话 JSON 备份。"); }
  if (body?.format !== "qa-core-conversations-v1" || body.owner !== owner) throw new Error("备份格式无效或不属于当前账号。");
  if (!Array.isArray(body.sessions) || !body.sessions.length || body.sessions.length > MAX_SAVED_SESSIONS) throw new Error("会话备份数量无效。");
  const additions = body.sessions.map(item => {
    if (!item || typeof item.title !== "string" || item.title.length > 80 || !Array.isArray(item.turns) || item.turns.length > MAX_SAVED_TURNS) throw new Error("会话备份格式无效。");
    const session = createConversation(undefined, item.turns.map(snapshot));
    session.title = item.title; session.customTitle = item.title;
    return session;
  });
  if (current.sessions.length + additions.length > MAX_SAVED_SESSIONS) throw new Error("合并后超过 24 个会话，请先导出并整理现有记录。");
  return {currentSessionId: additions[0].id, sessions: [...current.sessions, ...additions]};
}
