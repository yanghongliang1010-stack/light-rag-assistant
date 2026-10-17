import assert from "node:assert/strict";
import { test } from "node:test";
import { webcrypto } from "node:crypto";
import { officeFilename, officeOutputMode, validateOfficeBlob } from "../src/state/office-documents.js";
import { createConversation, normalizeConversationWorkspace } from "../src/state/session.js";
import { advanceAuthenticationRevision, downloadOfficeFile } from "../src/api/client.js";
globalThis.crypto ??= webcrypto;
const XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const pdf = () => new Blob(["%PDF-public-test"], { type: "application/pdf" });
function mock(t, fetcher) {
  const previous = [globalThis.fetch, Object.getOwnPropertyDescriptor(globalThis, "document")];
  globalThis.fetch = fetcher;
  globalThis.document = { cookie: "qa_core_csrf=public-token" };
  t.after(() => {
    globalThis.fetch = previous[0];
    if (previous[1]) Object.defineProperty(globalThis, "document", previous[1]); else delete globalThis.document;
  });
}
test("office choices reject unknown modes", () => {
  for (const format of ["auto", "text", "xlsx", "pdf"]) assert.equal(officeOutputMode(format), format);
  assert.equal(officeOutputMode("exe"), "auto");
});
test("format preferences remain independent and survive history normalization", () => {
  const first = createConversation(), second = createConversation();
  first.outputFormat = "pdf"; second.outputFormat = "xlsx";
  const workspace = normalizeConversationWorkspace({ currentSessionId: first.id, sessions: [first, second] });
  assert.equal(workspace.sessions.find(s => s.id === first.id).outputFormat, "pdf");
  assert.equal(workspace.sessions.find(s => s.id === second.id).outputFormat, "xlsx");
});
test("UTF8 and plain attachment names are handled safely", () => {
  assert.equal(officeFilename("attachment; filename=report.xlsx; filename*=UTF-8''%E5%95%86%E5%93%81.xlsx", "xlsx"), "商品.xlsx");
  assert.equal(officeFilename('attachment; filename="report.pdf"', "pdf"), "report.pdf");
  assert.equal(officeFilename("attachment; filename=../../bad.pdf", "pdf"), "bad.pdf");
  assert.equal(officeFilename("attachment; filename=bad.exe", "pdf"), "办公文件.pdf");
});
test("malformed encoding falls back without an exception", () => {
  assert.equal(officeFilename("attachment; filename*=UTF-8''%GG", "pdf"), "办公文件.pdf");
});
test("valid PDF and XLSX signatures pass", async () => {
  await validateOfficeBlob(pdf(), "pdf");
  await validateOfficeBlob(new Blob(["PK12345"], { type: XLSX }), "xlsx");
});
test("HTML, wrong signatures and empty files are rejected", async () => {
  await assert.rejects(validateOfficeBlob(new Blob(["<html>"], { type: "text/html" }), "pdf"), /格式异常/);
  await assert.rejects(validateOfficeBlob(new Blob(["invalid"], { type: "application/pdf" }), "pdf"), /内容异常/);
  await assert.rejects(validateOfficeBlob(new Blob([], { type: XLSX }), "xlsx"), /大小异常/);
});
test("download posts CSRF and returns the verified blob and Chinese filename", async t => {
  let captured;
  mock(t, async (path, options) => {
    captured = { path, options };
    return new Response(pdf(), { headers: { "Content-Type": "application/pdf", "Content-Disposition": "attachment; filename*=UTF-8''%E6%8A%A5%E5%91%8A.pdf" } });
  });
  const result = await downloadOfficeFile("public/id", "pdf");
  assert.match(captured.path, /public%2Fid/);
  assert.equal(captured.options.headers["X-CSRF-Token"], "public-token");
  assert.equal(captured.options.method, "POST");
  assert.deepEqual(JSON.parse(captured.options.body), { format: "pdf" });
  assert.equal(result.filename, "报告.pdf");
});
test("expiry exposes retry state rather than downloading an error body", async t => {
  mock(t, async () => new Response(JSON.stringify({ detail: "文件已过期，请重新生成。" }), { status: 410, headers: { "Content-Type": "application/json" } }));
  await assert.rejects(downloadOfficeFile("public", "pdf"), error => error.status === 410 && /过期/.test(error.message));
});
test("authentication changes reject a late binary response", async t => {
  let release;
  mock(t, () => new Promise(resolve => { release = resolve; }));
  const pending = downloadOfficeFile("public", "pdf");
  advanceAuthenticationRevision();
  release(new Response(pdf(), { headers: { "Content-Type": "application/pdf" } }));
  await assert.rejects(pending, error => error.name === "AbortError");
});
test("stalled response body times out and releases the request", async t => {
  mock(t, async () => ({ ok: true, status: 200, headers: new Headers(), blob: () => new Promise(() => {}) }));
  await assert.rejects(downloadOfficeFile("public", "pdf", { timeoutMs: 10 }), /文件下载超时/);
});
