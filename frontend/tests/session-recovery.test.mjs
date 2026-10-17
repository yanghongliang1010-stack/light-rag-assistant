import assert from "node:assert/strict";
import { webcrypto } from "node:crypto";
import { beforeEach, test } from "node:test";

import {
  CHAT_SESSION_KEY,
  CHAT_STORAGE_KEY,
  CHAT_WORKSPACE_KEY,
  createConversation,
  loadConversationWorkspace,
  persistConversationWorkspace,
} from "../src/state/session.js";

function memoryStorage() {
  const values = new Map();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, String(value)),
    removeItem: (key) => values.delete(key),
  };
}

beforeEach(() => {
  globalThis.crypto ??= webcrypto;
  globalThis.localStorage = memoryStorage();
  globalThis.sessionStorage = memoryStorage();
});

test("reload recovers a pending question without changing completed answers", () => {
  const completed = { id: "done", question: "公开合成已完成问题", status: "complete", answer: "公开合成回答" };
  const pending = { id: "waiting", question: "公开合成等待问题", status: "pending", streamStatus: "等待中" };
  const conversation = createConversation(undefined, [completed, pending]);
  persistConversationWorkspace({ currentSessionId: conversation.id, sessions: [conversation] });
  // While the page is alive its persisted pending request remains pending.
  assert.equal(JSON.parse(localStorage.getItem(CHAT_WORKSPACE_KEY)).sessions[0].turns[1].status, "pending");

  const restored = loadConversationWorkspace();
  assert.deepEqual(restored.sessions[0].turns[0], completed);
  assert.equal(restored.sessions[0].turns[1].status, "error");
  assert.equal(restored.sessions[0].turns[1].question, pending.question);
  assert.equal(restored.sessions[0].turns[1].streamStatus, "");
  assert.equal(restored.currentSessionId, conversation.id);
  assert.equal(JSON.parse(localStorage.getItem(CHAT_WORKSPACE_KEY)).sessions[0].turns[1].status, "error");
});

test("legacy waiting conversations also recover without losing their question", () => {
  const conversation = createConversation();
  sessionStorage.setItem(CHAT_SESSION_KEY, conversation.id);
  sessionStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify([{ id: "legacy", question: "旧版公开合成问题", status: "pending" }]));

  const restored = loadConversationWorkspace();
  assert.equal(restored.currentSessionId, conversation.id);
  assert.equal(restored.sessions[0].turns[0].status, "error");
  assert.equal(restored.sessions[0].turns[0].question, "旧版公开合成问题");
});
