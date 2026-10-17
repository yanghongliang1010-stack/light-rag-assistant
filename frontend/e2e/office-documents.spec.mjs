import {loginSynthetic,openManualUpload} from './helpers.mjs';
import { test as base, expect } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const python = fileURLToPath(new URL("../../.venv/bin/python", import.meta.url));
const test = base.extend({
  healthyPage: [async ({ page, context }, use) => {
    const errors = [], external = [];
    page.on("pageerror", error => errors.push(error.message));
    await context.route("**/*", route => {
      const url = new URL(route.request().url());
      if (url.hostname === "127.0.0.1") return route.continue();
      external.push(url.href);
      return route.abort();
    });
    await use(page);
    expect(errors, "application JavaScript errors").toEqual([]);
    expect(external, "automatic external requests").toEqual([]);
    await expect(page.locator("vite-error-overlay")).toHaveCount(0);
  }, { auto: true }],
});

/* 原登录助手（旧内联门禁，已注释）：
async function login(page) {
  await page.goto("/");
  await page.locator(".auth-gate").getByRole("button", { name: "管理员登录", exact: true }).click();
  await page.getByLabel("用户名", { exact: false }).fill("synthetic.owner");
  await page.getByLabel("密码", { exact: false }).fill("Synthetic-Only-2026!");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.locator(".chat__main")).toBeVisible();
}
*/
// 原直接复用账号上次会话，会把旧文件误算成本用例结果。
async function login(page){
 await loginSynthetic(page);
 await page.getByRole('button',{name:'新建会话',exact:true}).filter({visible:true}).first().click();
 await expect(page.locator('.msg__answer')).toHaveCount(0);
}
async function send(page, question) {
  const count = await page.locator(".msg__answer").count();
  await page.locator("#question-input").fill(question);
  await page.getByRole("button", { name: "发送问题", exact: true }).click();
  await expect(page.locator(".msg__answer")).toHaveCount(count + 1);
  await expect(page.getByRole("button", { name: "发送问题", exact: true })).toBeVisible();
}
async function download(page, card, format, testInfo, name = "office") {
  const [file] = await Promise.all([
    page.waitForEvent("download"),
    card.getByRole("button", { name: format === "xlsx" ? "下载 Excel" : "下载 PDF", exact: true }).click(),
  ]);
  expect(file.suggestedFilename()).toMatch(new RegExp("[\\u4e00-\\u9fff].*\\." + format + "$"));
  expect(await file.failure()).toBeNull();
  const path = testInfo.outputPath(name + "." + format);
  await file.saveAs(path);
  const bytes = await readFile(path);
  expect(bytes.subarray(0, format === "pdf" ? 5 : 2).toString()).toBe(format === "pdf" ? "%PDF-" : "PK");
  await expect(card.getByRole("button", { name: "下载 Excel", exact: true })).toBeEnabled();
  return path;
}
const verify = (path, code) => execFileSync(python, ["-c", code, path], { encoding: "utf8" });

test("自然提问生成商品表，两个格式下载同一快照与数值", async ({ page }, testInfo) => {
  await login(page);
  const posts = [];
  page.on("request", request => { if (request.url().endsWith("/chat/stream")) posts.push(request.postDataJSON()); });
  await send(page, "请帮我生成商品清单Excel");
  const card = page.locator(".office-card");
  await expect(card).toContainText("商品目录");
  await expect(card).toContainText("3 行");
  await card.locator("summary").click();
  await expect(card.locator("tbody tr")).toHaveCount(3);
  await expect(card).toContainText("P1001");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  const xlsx = await download(page, card, "xlsx", testInfo, "商品目录");
  verify(xlsx, "import sys,zipfile\nfrom xml.etree import ElementTree as E\nz=zipfile.ZipFile(sys.argv[1]); ns={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}\ns=''.join(E.fromstring(z.read('xl/sharedStrings.xml')).itertext()); assert all(x in s for x in ['P1001','P1002','P1003','来源'])\nt=E.fromstring(z.read('xl/worksheets/sheet1.xml')); assert len(t.findall('.//m:row',ns))==4; assert not t.findall('.//m:f',ns); assert t.find('m:autoFilter',ns) is not None\nstrings=[''.join(si.itertext()) for si in E.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si',ns)]; prices={}\nfor row in t.findall('.//m:row',ns)[1:]:\n cells=row.findall('m:c',ns); sku=strings[int(cells[0].find('m:v',ns).text)]; price=float(next(c.find('m:v',ns).text for c in cells if c.get('r').startswith('C'))); prices[sku]=price\nassert prices=={'P1001':399,'P1002':89,'P1003':529}");
  const pdf = await download(page, card, "pdf", testInfo, "商品目录");
  verify(pdf, "import sys\nfrom pypdf import PdfReader\nt=''.join(p.extract_text() for p in PdfReader(sys.argv[1]).pages); assert all(x in t for x in ['P1001','P1002','P1003','399','商品目录','来源'])");
  expect(posts).toHaveLength(1);
  await page.screenshot({ path: testInfo.outputPath("office-preview.png") });
});

test("默认自动输出、普通回复转文件、草稿与刷新保持", async ({ page }, testInfo) => {
  await login(page);
  await expect(page.locator(".chat__composer-shell")).toHaveCSS("width", "600px");
  /* 旧版：从输入区选择 text 格式后再提问。
  await page.getByLabel("输出格式", { exact: true }).selectOption("text");
  */
  await expect(page.getByLabel("输出格式", { exact: true })).toHaveCount(0);
  await send(page, "P1001 的价格是多少？");
  await expect(page.locator(".office-card")).toHaveCount(0);
  await page.locator("#question-input").fill("未提交的办公草稿");
  await page.locator(".msg__actions").getByRole("button", { name: "生成 PDF", exact: true }).click();
  await expect(page.locator(".office-card")).toHaveCount(1);
  await expect(page.locator("#question-input")).toHaveValue("未提交的办公草稿");
  await download(page, page.locator(".office-card"), "pdf", testInfo, "问答报告");
  /* 旧版：把 PDF 设为会话默认格式并检查刷新后的选择状态。
  await page.getByLabel("输出格式", { exact: true }).selectOption("pdf");
  */
  await page.reload();
  await expect(page.locator(".office-card")).toHaveCount(1);
  await expect(page.getByLabel("输出格式", { exact: true })).toHaveCount(0);
  await expect(page.locator("#question-input")).toHaveValue("未提交的办公草稿");
  await download(page, page.locator(".office-card"), "xlsx", testInfo, "刷新后报告");
});

test("三个办公模板保持空白可编辑，输入表格字面量不成为公式", async ({ page }, testInfo) => {
  await login(page);
  for (const title of ["任务清单", "会议纪要", "工作周报"]) {
    await send(page, "生成" + title + "空白模板");
    const card = page.locator(".office-card").last();
    await expect(card).toContainText("空白模板 · 8 行");
    await card.locator("summary").click();
    await expect(card.locator("tbody tr")).toHaveCount(8);
    expect((await card.locator("tbody").innerText()).trim()).toBe("");
    const path = await download(page, card, "xlsx", testInfo, title);
    verify(path, "import sys,zipfile\nfrom xml.etree import ElementTree as E\nz=zipfile.ZipFile(sys.argv[1]); n={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}; t=E.fromstring(z.read('xl/worksheets/sheet1.xml')); s=[''.join(x.itertext()) for x in E.fromstring(z.read('xl/sharedStrings.xml'))]; rows=t.findall('m:sheetData/m:row',n)[1:]; assert len(rows)==8; assert all(c.get('t')=='s' and s[int(c.find('m:v',n).text)]=='' for r in rows for c in r.findall('m:c',n))");
  }
  await send(page, "生成Excel\n|编号|备注|\n|---|---|\n|0012|=1+1|");
  const path = await download(page, page.locator(".office-card").last(), "xlsx", testInfo, "输入表格");
  verify(path, "import sys,zipfile\nz=zipfile.ZipFile(sys.argv[1]); s=z.read('xl/sharedStrings.xml').decode(); assert '0012' in s and '=1+1' in s; assert '<f>' not in z.read('xl/worksheets/sheet1.xml').decode()");
});

test("下载故障重试与文件过期重生成不覆盖草稿", async ({ page }, testInfo) => {
  await login(page);
  await send(page, "生成商品清单Excel");
  const card = page.locator(".office-card").first();
  await page.locator("#question-input").fill("保留下一道问题");
  await page.route("**/chat/documents/*/download", route => route.fulfill({ status: 503, json: { detail: "合成下载故障，请重试" } }));
  await card.getByRole("button", { name: "下载 PDF", exact: true }).click();
  await expect(card.getByRole("alert")).toContainText("合成下载故障");
  await expect(card.getByRole("button", { name: "下载 PDF", exact: true })).toBeEnabled();
  await page.unroute("**/chat/documents/*/download");
  await download(page, card, "pdf", testInfo, "恢复下载");
  await page.route("**/chat/documents/*/download", route => route.fulfill({ status: 410, json: { detail: "文件已过期或服务已重启，请重新生成。" } }));
  await card.getByRole("button", { name: "下载 Excel", exact: true }).click();
  await expect(card.getByRole("button", { name: "重新生成文件", exact: true })).toBeVisible();
  await expect(card.getByRole("button", { name: "下载 Excel", exact: true })).toBeDisabled();
  await page.unroute("**/chat/documents/*/download");
  await card.getByRole("button", { name: "重新生成文件", exact: true }).click();
  await expect(page.locator(".office-card")).toHaveCount(2);
  await expect(page.locator("#question-input")).toHaveValue("保留下一道问题");
  await download(page, page.locator(".office-card").last(), "xlsx", testInfo, "重新生成");
});

test("文件生成停止与重试保持格式，取消响应不回填", async ({ page }, testInfo) => {
  await login(page);
  await send(page, "P1001 的价格是多少？");
  const held = [];
  await page.route("**/chat/stream", route => held.push({ route, payload: route.request().postDataJSON() }));
  /* 旧版：通过输入区选择 PDF 并把它作为首次提问格式。
  await page.getByLabel("输出格式", { exact: true }).selectOption("pdf");
  await page.locator("#question-input").fill("P1001 的价格是多少？");
  await page.getByRole("button", { name: "发送问题", exact: true }).click();
  */
  await page.locator(".msg__actions").last().getByRole("button", { name: "生成 PDF", exact: true }).click();
  await expect.poll(() => held.length).toBe(1);
  await page.getByRole("button", { name: "停止回答", exact: true }).click();
  await expect(page.locator(".msg__answer").last()).toContainText("已停止回答");
  await page.getByRole("button", { name: "重试", exact: true }).click();
  await expect.poll(() => held.length).toBe(2);
  expect(held[0].payload.output_format).toBe("pdf");
  expect(held[1].payload.output_format).toBe("pdf");
  expect(held[1].payload.client_turn_id).not.toBe(held[0].payload.client_turn_id);
  await held[1].route.continue();
  await expect(page.locator(".office-card")).toHaveCount(1);
  await held[0].route.fulfill({ contentType: "text/event-stream", body: 'event: complete\ndata: {"answer":"STALE-OFFICE-RESPONSE","document":{"id":"old-file","title":"旧文件"}}\n\n' }).catch(() => {});
  await expect(page.locator(".chat__main")).not.toContainText("STALE-OFFICE-RESPONSE");
  await expect(page.locator(".chat__main")).not.toContainText("旧文件");
  await download(page, page.locator(".office-card"), "pdf", testInfo, "重试文件");
});

test("格式错误可恢复，预览只展示十行而下载保留全部数据", async ({ page }, testInfo) => {
  await login(page);
  await send(page, "生成Excel\n|编号|数值|\n|---|---|\n|1|2|3|");
  await expect(page.locator(".msg__answer")).toContainText("列数");
  await expect(page.locator(".office-card")).toHaveCount(0);
  const rows = Array.from({ length: 11 }, (_, index) => "|ROW-" + index + "|" + index + "|").join("\n");
  await send(page, "生成Excel\n|编号|数值|\n|---|---|\n" + rows);
  const card = page.locator(".office-card");
  await card.locator("summary").click();
  await expect(card).toContainText("显示前 10 行，共 11 行；下载包含全部行");
  await expect(card.locator("tbody tr")).toHaveCount(10);
  const path = await download(page, card, "xlsx", testInfo, "完整11行");
  verify(path, "import sys,zipfile\nfrom xml.etree import ElementTree as E\nz=zipfile.ZipFile(sys.argv[1]); n={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}; t=E.fromstring(z.read('xl/worksheets/sheet1.xml')); assert len(t.findall('m:sheetData/m:row',n))==12; s=z.read('xl/sharedStrings.xml').decode(); assert all('ROW-'+str(i)+'<' in s for i in range(11))");
});
