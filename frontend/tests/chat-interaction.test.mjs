import assert from "node:assert/strict";
import { test } from "node:test";
import { createConversationRequests, isAtConversationBottom, shouldSendQuestion } from "../src/state/chat-requests.js";
import { groupConversations } from "../src/state/conversation-history.js";
import { createConversation, MAX_SAVED_SESSIONS, MAX_SAVED_TURNS, normalizeConversationWorkspace } from "../src/state/session.js";
import { webcrypto } from "node:crypto";
globalThis.crypto ??= webcrypto;

test("parallel conversations accept only their own request and authentication epoch", () => {
  const requests = createConversationRequests();
  const first = requests.begin("first", "owner", "one", 1);
  const second = requests.begin("second", "owner", "two", 1);
  assert.equal(requests.begin("first", "owner", "duplicate", 1), null);
  assert.equal(requests.accepts(first, "owner", 1), true);
  assert.equal(requests.accepts(first, "different", 1), false);
  assert.equal(requests.accepts(first, "owner", 2), false);
  requests.finish(first);
  assert.equal(requests.accepts(second, "owner", 1), true);
});

test("stopping and retrying rejects a late completion without finishing the new request", () => {
  const requests = createConversationRequests();
  const stopped = requests.begin("same", "owner", "old", 4);
  requests.cancel("same");
  assert.equal(stopped.controller.signal.aborted, true);
  const retry = requests.begin("same", "owner", "new", 4);
  assert.equal(requests.accepts(stopped, "owner", 4), false);
  assert.equal(requests.finish(stopped), false);
  assert.equal(requests.get("same"), retry);
  requests.cancelAll();
  assert.equal(retry.controller.signal.aborted, true);
  assert.equal(requests.get("same"), null);
});

test("Enter does not submit during Chinese IME composition or Shift+Enter", () => {
  assert.equal(shouldSendQuestion({ key: "Enter", shiftKey: false, isComposing: false, keyCode: 13 }), true);
  assert.equal(shouldSendQuestion({ key: "Enter", shiftKey: true, isComposing: false }), false);
  assert.equal(shouldSendQuestion({ key: "Enter", isComposing: true }), false);
  assert.equal(shouldSendQuestion({ key: "Enter", isComposing: false, keyCode: 229 }), false);
});

test("reading previous messages disables automatic following", () => {
  assert.equal(isAtConversationBottom({ scrollHeight: 1000, clientHeight: 400, scrollTop: 100 }), false);
  assert.equal(isAtConversationBottom({ scrollHeight: 1000, clientHeight: 400, scrollTop: 590 }), true);
});

test("calendar groups and search include saved answers without mutating history", () => {
  const now = new Date(2026, 9, 3, 12);
  const history = [
    { id: "old", title: "旧问题", updatedAt: new Date(2026, 8, 1, 10).toISOString(), turns: [{ answer: "唯一公开合成答案" }] },
    { id: "today", title: "今天", updatedAt: new Date(2026, 9, 3, 10).toISOString(), turns: [] },
    { id: "yesterday", title: "昨天", updatedAt: new Date(2026, 9, 2, 23).toISOString(), turns: [] },
    { id: "week", title: "本周", updatedAt: new Date(2026, 8, 29, 10).toISOString(), turns: [] },
  ];
  assert.deepEqual(groupConversations(history, "", now).map(group => group.id), ["today", "yesterday", "week", "earlier"]);
  assert.deepEqual(groupConversations(history, "唯一公开", now)[0].sessions.map(session => session.id), ["old"]);
  assert.equal(history[0].id, "old");
});

test("normalization preserves a renamed title and conversation draft while enforcing the visible limits", () => {
  const conversation = createConversation(undefined, Array.from({ length: 25 }, (_, index) => ({ id: `${index}`, question: `问题 ${index}` })));
  conversation.customTitle = "我的合成会话";
  conversation.draft = "尚未发送的公开合成问题";
  const normalized = normalizeConversationWorkspace({ currentSessionId: conversation.id, sessions: [conversation] });
  assert.equal(normalized.sessions[0].turns.length, MAX_SAVED_TURNS);
  assert.equal(normalized.sessions[0].title, conversation.customTitle);
  assert.equal(normalized.sessions[0].draft, conversation.draft);
});

test("opening an older conversation does not change its updated time or evict the current conversation", () => {
  const sessions = Array.from({ length: MAX_SAVED_SESSIONS + 3 }, (_, index) => ({ ...createConversation(), updatedAt: new Date(2026, 8, 1 + index).toISOString() }));
  const selected = sessions[0];
  const normalized = normalizeConversationWorkspace({ currentSessionId: selected.id, sessions });
  assert.equal(normalized.sessions.length, MAX_SAVED_SESSIONS);
  assert.equal(normalized.currentSessionId, selected.id);
  assert.equal(normalized.sessions.find(item => item.id === selected.id).updatedAt, selected.updatedAt);
});
