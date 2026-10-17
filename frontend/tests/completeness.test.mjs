import assert from "node:assert/strict";
import {test} from "node:test";
import {readFileSync} from "node:fs";
import {webcrypto} from "node:crypto";
import {exportConversationArchive, importConversationArchive} from "../src/state/conversation-archive.js";
import {createConversation} from "../src/state/session.js";
import * as knowledge from "../src/state/knowledge-publish.js";
import {knowledgeOverlapPercent, normalizeKnowledgeChunking} from "../src/state/knowledge-chunking.js";

globalThis.crypto ??= webcrypto;
const owner = "public-owner";
function workspace() {
  const session = createConversation(undefined, [{question: "公开问题", answer: "公开回答", status: "complete", executionId: "old-runtime", document: {id: "expired"}}]);
  return {currentSessionId: session.id, sessions: [session]};
}
test("archives preserve question and answer and generate fresh session identities", () => {
  const old = workspace(), text = exportConversationArchive(old, owner);
  const current = workspace(), imported = importConversationArchive(text, owner, current);
  assert.equal(imported.sessions.length, 2);
  assert.notEqual(imported.currentSessionId, old.currentSessionId);
  assert.equal(imported.sessions[1].turns[0].answer, "公开回答");
  assert.equal(imported.sessions[1].turns[0].executionId, undefined);
  assert.equal(imported.sessions[1].turns[0].document, undefined);
});
test("archive owner boundaries reject another account", () => {
  assert.throws(() => importConversationArchive(exportConversationArchive(workspace(), owner), "other", workspace()), /当前账号/);
  assert.throws(() => exportConversationArchive(workspace(), ""), /登录/);
});
test("malformed, empty, oversized, and wrong archive formats are rejected", () => {
  for (const text of ["{", "null", JSON.stringify({format:"other"}), "x".repeat(2000001), JSON.stringify({format:"qa-core-conversations-v1", owner, sessions:[]})]) {
    assert.throws(() => importConversationArchive(text, owner, workspace()));
  }
});
test("import cannot silently evict current sessions", () => {
  const current = workspace(); current.sessions = Array.from({length:24}, () => createConversation());
  assert.throws(() => importConversationArchive(exportConversationArchive(workspace(), owner), owner, current), /超过 24/);
  assert.equal(current.sessions.length, 24);
});
test("oversized turn text and invalid session arrays fail before persistence", () => {
  const record = JSON.parse(exportConversationArchive(workspace(), owner));
  record.sessions[0].turns[0].question = "x".repeat(1001);
  assert.throws(() => importConversationArchive(JSON.stringify(record), owner, workspace()), /容量/);
  record.sessions[0].turns = Array.from({length:21}, () => ({question:"x",answer:"x"}));
  assert.throws(() => importConversationArchive(JSON.stringify(record), owner, workspace()), /格式/);
});
test("archives cannot reintroduce privileged runtime metadata or scripts as executable fields", () => {
  const record = JSON.parse(exportConversationArchive(workspace(), owner));
  record.sessions[0].turns[0].sessionContext = {admin:true};
  const restored = importConversationArchive(JSON.stringify(record), owner, workspace());
  assert.equal(restored.sessions.at(-1).turns[0].sessionContext, undefined);
});
test("retained-only knowledge and combined limits use the final membership", () => {
  const retainedDocuments = [{source_name:"已授权资料"}];
  const valid = knowledge.inspectKnowledgeDraft({versionKey:"public-v2", documents:[], retainedDocuments});
  assert.equal(valid.issues.length, 0);
  assert.ok(knowledge.inspectKnowledgeDraft({versionKey:"public-v2", documents:[], retainedDocuments:Array(21).fill(retainedDocuments[0])}).issues.length);
});
test("replacement must explicitly stop retaining the old named document", () => {
  const document = {id:"new",source_name:"公开规则",authorization_scope_ref:"public-local",document_kind:"POLICY",content_mode:"text",text:"公开新内容",content_blocks:[]};
  const result = knowledge.inspectKnowledgeDraft({versionKey:"public-v2", documents:[document], retainedDocuments:[{source_name:document.source_name}]});
  assert.ok(result.issues.some(item => item.field === "source_name"));
  assert.equal(knowledge.inspectKnowledgeDraft({versionKey:"public-v2", documents:[document]}).issues.length, 0);
});

function knowledgeView(overrides = {}) {
  const state = {authEpoch:1};
  const api = {knowledgeBases: async () => [], checkKnowledgeDuplicates: async () => ({duplicate_source_names:[]}),
    publishKnowledge: async () => ({version_key:"public-v2",document_count:1,cache_cleanup_state:"completed"}),
    retryKnowledgeCache: async () => ({cache_cleanup_state:"completed"}), ...overrides};
  const script = readFileSync(new URL("../src/views/KnowledgeView.vue", import.meta.url),"utf8").match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*;$/gm,"");
  const scope = {computed: fn => ({get value(){return fn();}}),ref:value=>({value}),nextTick:async()=>{},onMounted:()=>{},onBeforeUnmount:()=>{},
    api, appState:state,isSignedIn:{value:true},openLogin:()=>{},defineExpose:()=>{},DOCUMENT_KINDS:[],formatTime:value=>value,
    knowledgeOverlapPercent,normalizeKnowledgeChunking,...knowledge};
  const names = ["publish","documents","versionKey","cacheMaintenanceFailed","cacheMaintenanceError","retryCacheMaintenance","baseVersion","retainedIds","publishing","publishMessage","publishError","loadVersions","versions"];
  const view = new Function(...Object.keys(scope),script+"\nreturn {"+names.join(",")+"};")(...Object.values(scope));
  view.versionKey.value = "public-v2";
  Object.assign(view.documents.value[0],{source_name:"公开规则",authorization_scope_ref:"public-local",text:"公开新内容"});
  return {view,api,state};
}
test("committed publication with failed maintenance is visible and retry does not republish", async () => {
  let publications=0, retries=0;
  const {view} = knowledgeView({publishKnowledge:async()=>{publications++;return {version_key:"public-v2",document_count:1,cache_cleanup_state:"best_effort_failed"};},
    retryKnowledgeCache:async()=>{retries++;return {cache_cleanup_state:"completed"};}});
  await view.publish();
  assert.equal(view.cacheMaintenanceFailed.value,true);
  assert.match(view.publishMessage.value,/已发布/);
  await view.retryCacheMaintenance(); await view.retryCacheMaintenance();
  assert.equal(view.cacheMaintenanceFailed.value,false);
  assert.equal(publications,1); assert.equal(retries,2);
});
test("maintenance retry failure stays recoverable and stale replies cannot mutate identity", async () => {
  let reject;
  const {view,state} = knowledgeView({retryKnowledgeCache:()=>new Promise((_,no)=>{reject=no;})});
  view.cacheMaintenanceFailed.value=true;
  const pending = view.retryCacheMaintenance();
  state.authEpoch++; reject(new Error("public-error"));
  await pending;
  assert.equal(view.cacheMaintenanceFailed.value,true);
  assert.equal(view.cacheMaintenanceError.value,"");
});
test("publication sends explicit retained version references, excluding bodies", async () => {
  let payload;
  const {view} = knowledgeView({publishKnowledge:async body=>{payload=body;return {version_key:"public-v2",document_count:2};}});
  view.baseVersion.value={knowledge_base_version_id:"public-base",documents:[{source_name:"旧规则",document_version_id:"public-document"}]};
  view.retainedIds.value=["public-document"];
  await view.publish();
  assert.equal(payload.base_version_id,"public-base");
  assert.deepEqual(payload.retained_document_version_ids,["public-document"]);
  assert.equal(payload.documents.length,1);
});
test("server publication conflict preserves the editor draft", async () => {
  const {view} = knowledgeView({publishKnowledge:async()=>{throw new Error("知识库已更新");}});
  await view.publish();
  assert.equal(view.documents.value[0].text,"公开新内容");
  assert.match(view.publishError.value,/已更新/);
  assert.equal(view.publishing.value,false);
});
