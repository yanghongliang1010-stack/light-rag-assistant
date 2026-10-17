import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import { webcrypto } from "node:crypto";
import vm from "node:vm";
import * as Vue from "vue";
import { parse, compileScript } from "@vue/compiler-sfc";
import * as appModule from "../src/state/app.js";
import * as sessionModule from "../src/state/session.js";
import * as apiModule from "../src/api/client.js";
import * as labels from "../src/state/labels.js";
import * as history from "../src/state/conversation-history.js";
import * as requests from "../src/state/chat-requests.js";
import * as layout from "../src/state/layout.js";
import * as chatLayout from "../src/components/chat/chat-layout.js";
import * as historySync from "../src/state/account-history-sync.js";
import * as officeDocuments from "../src/state/office-documents.js";

globalThis.crypto ??= webcrypto;
globalThis.CustomEvent ??= class CustomEvent extends Event {
  constructor(type, options = {}) { super(type); this.detail = options.detail; }
};

const { descriptor } = parse(readFileSync(new URL("../src/views/ChatView.vue", import.meta.url), "utf8"), { filename: "ChatView.vue" });
const script = compileScript(descriptor, { id: "actual-chat-owner-isolation" }).content;
const runtimeScript = `${script.replace(/^import .*;$/gm, "").replace("export default", "const component =")}\ncomponent;`;

function makeStorage() {
  const data = new Map(), writes = [];
  return {
    writes,
    getItem: key => data.get(key) ?? null,
    setItem(key, value) {
      data.set(key, String(value));
      writes.push({ key, value: String(value), owner: data.get(sessionModule.CHAT_OWNER_KEY) });
    },
    removeItem: key => data.delete(key),
  };
}

function mountChat(t) {
  const savedGlobals = new Map(["localStorage", "sessionStorage", "window", "document", "fetch"].map(key => [key, Object.getOwnPropertyDescriptor(globalThis, key)]));
  const storage = makeStorage();
  const timers = new Map();
  let timerId = 0, networkCalls = 0;
  const later = callback => { timers.set(++timerId, callback); return timerId; };
  const clearLater = id => timers.delete(id);
  globalThis.localStorage = storage;
  globalThis.sessionStorage = makeStorage();
  globalThis.window = Object.assign(new EventTarget(), {
    localStorage: storage, location: { hash: "#question" }, innerWidth: 1440, innerHeight: 900, setTimeout: later,
  });
  globalThis.document = Object.assign(new EventTarget(), { cookie: "", querySelector: () => null });
  globalThis.fetch = () => { networkCalls += 1; throw new Error("This lifecycle regression must not call any network service."); };
  appModule.setSignedOut();
  appModule.setSignedIn("public-owner-a");

  // Compile the shipped SFC setup; use actual Vue watches, hooks and app/session modules.
  const context = vm.createContext({
    ...Vue, ...apiModule, ...historySync, ...appModule, ...sessionModule, ...labels, ...history, ...requests, ...layout, ...chatLayout, ...officeDocuments,
    api: { ...apiModule.api, personalHistory: async () => ({ workspace: null, revision: 0 }), savePersonalHistory: async payload => ({ revision: payload.revision + 1 }) },
    AppButton: {}, AppIcon: {}, AnswerContent: {}, OfficeDocumentCard: {}, window, document, crypto: globalThis.crypto,
    setTimeout: later, clearTimeout: clearLater, AbortController, console,
  });
  const Chat = vm.runInContext(runtimeScript, context);
  const states = [];
  const actualSetup = Chat.setup;
  Chat.setup = (props, ctx) => { const state = actualSetup(props, ctx); states.push(state); return state; };
  Chat.render = () => null; // Only DOM rendering is omitted; component lifecycle runs in Vue's renderer.
  const node = (type, text = "") => ({ type, text, children: [], parent: null });
  const renderer = Vue.createRenderer({
    insert(child, parent, anchor = null) {
      if (child.parent) child.parent.children.splice(child.parent.children.indexOf(child), 1);
      child.parent = parent;
      const index = anchor ? parent.children.indexOf(anchor) : -1;
      if (index < 0) parent.children.push(child); else parent.children.splice(index, 0, child);
    },
    remove(child) {
      if (child.parent) child.parent.children.splice(child.parent.children.indexOf(child), 1);
      child.parent = null;
    },
    createElement: type => node(type), createText: text => node("#text", text), createComment: text => node("#comment", text),
    setText: (target, text) => { target.text = text; }, setElementText: (target, text) => { target.text = text; },
    parentNode: target => target.parent,
    nextSibling: target => target.parent?.children[target.parent.children.indexOf(target) + 1] || null,
    patchProp: () => {},
  });
  const shown = Vue.ref(true);
  const Shell = Vue.defineComponent({
    setup() {
      // Match App's authEpoch-keyed content so switching identity destroys the real old Chat.
      return () => Vue.h("section", { key: appModule.appState.authEpoch },
        shown.value && appModule.appState.signedInUserId ? [Vue.h(Chat, { status: {} })] : []);
    },
  });
  const app = renderer.createApp(Shell);
  app.mount(node("root"));
  t.after(async () => {
    app.unmount();
    await Vue.nextTick();
    assert.equal(networkCalls, 0);
    for (const [key, descriptor] of savedGlobals) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key];
    }
  });
  return {
    states, shown, storage, timers,
    workspace: () => JSON.parse(storage.getItem(sessionModule.CHAT_WORKSPACE_KEY) || "null"),
  };
}

async function typeDraft(fixture, marker) {
  // 新版读取数据库历史后才开放真实输入；等同实际模板的historyReady门禁。
  for (let n = 0; n < 8 && !fixture.states[0].historyReady.value; n++) await Vue.nextTick();
  assert.equal(fixture.states[0].historyReady.value, true);
  await Vue.nextTick();
  fixture.states[0].draft.value = marker;
  await Vue.nextTick();
  assert.equal(fixture.timers.size, 1, "The actual Chat watcher must schedule its delayed save.");
  return [...fixture.timers.values()][0];
}

function assertNoOldOwnerContent(fixture, marker, owner) {
  assert.equal(fixture.storage.getItem(sessionModule.CHAT_OWNER_KEY), owner);
  assert.equal(JSON.stringify(fixture.workspace()).includes(marker), false);
  assert.equal(fixture.storage.writes.filter(write => write.key === sessionModule.CHAT_WORKSPACE_KEY && write.owner === owner && write.value.includes(marker)).length, 0);
}

test("ordinary same-owner Chat destruction preserves the current draft", async t => {
  const fixture = mountChat(t), marker = "公开合成同身份未发送问题";
  await typeDraft(fixture, marker);
  fixture.shown.value = false;
  await Vue.nextTick();
  assert.equal(fixture.states.length, 1);
  assert.equal(fixture.workspace().sessions[0].draft, marker);
  assert.equal(fixture.storage.getItem(sessionModule.CHAT_OWNER_KEY), "public-owner-a");
});

test("authEpoch-keyed Chat destruction cannot persist the previous owner's history into the next owner", async t => {
  const fixture = mountChat(t), marker = "公开合成A身份草稿及历史";
  await typeDraft(fixture, marker);
  fixture.states[0].currentSession.value.turns.push({ id: "public-old-turn", question: marker, answer: marker, status: "complete" });
  appModule.setSignedIn("public-owner-b");
  assert.equal(fixture.workspace(), null, "The real owner binder must clear the previous workspace first.");
  await Vue.nextTick();
  assert.equal(fixture.states.length, 2, "Vue must destroy and remount Chat for the new authentication epoch.");
  assertNoOldOwnerContent(fixture, marker, "public-owner-b");
  assert.equal(fixture.states[1].draft.value, "");
  assert.equal(fixture.states[1].turns.value.length, 0);
});

test("a captured late Chat draft callback cannot write into the newly bound owner", async t => {
  const fixture = mountChat(t), marker = "公开合成迟到草稿";
  const pendingDraft = await typeDraft(fixture, marker);
  appModule.setSignedIn("public-owner-b");
  assert.equal(fixture.timers.size, 0, "The synchronous identity watcher cancels the scheduled timer.");
  pendingDraft(); // An already captured callback still needs the save boundary, even after cancellation.
  assert.equal(fixture.workspace(), null, "No old draft may be written before the new Chat mounts.");
  await Vue.nextTick();
  assertNoOldOwnerContent(fixture, marker, "public-owner-b");
  fixture.states[1].draft.value = "公开合成B身份新草稿";
  await Vue.nextTick();
  fixture.states[1].saveDraft();
  const currentWorkspace = fixture.storage.getItem(sessionModule.CHAT_WORKSPACE_KEY);
  pendingDraft(); // The disposed instance must also leave an existing new-owner draft intact.
  assert.equal(fixture.storage.getItem(sessionModule.CHAT_WORKSPACE_KEY), currentWorkspace);
});

test("same-account logout and login before Vue remount cannot resurrect cleared drafts", async t => {
  const fixture = mountChat(t), marker = "公开合成退出前草稿";
  await typeDraft(fixture, marker);
  appModule.setSignedOut();
  appModule.setSignedIn("public-owner-a");
  assert.equal(fixture.workspace(), null);
  await Vue.nextTick();
  assert.equal(fixture.states.length, 2);
  assertNoOldOwnerContent(fixture, marker, "public-owner-a");
  assert.equal(fixture.states[1].draft.value, "");
});
