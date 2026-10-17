import {loginSynthetic,openManualUpload} from './helpers.mjs';
import {test as base, expect} from "@playwright/test";
import {randomUUID} from "node:crypto";
import {readFile} from "node:fs/promises";
import {execFileSync} from "node:child_process";
import {fileURLToPath} from "node:url";
const python=fileURLToPath(new URL("../../.venv/bin/python",import.meta.url));
const backend=fileURLToPath(new URL("../../backend",import.meta.url));

const test = base.extend({health: [async ({page,context},use) => {
  const errors=[],external=[];
  page.on("pageerror",error=>errors.push(error.message));
  await context.route("**/*",route=>{
    if(new URL(route.request().url()).hostname==="127.0.0.1") return route.continue();
    external.push(route.request().url());return route.abort();
  });
  await use(page);
  expect(errors).toEqual([]);expect(external).toEqual([]);
  await expect(page.locator("vite-error-overlay")).toHaveCount(0);
}, {auto:true}]});
/* 原登录助手（旧内联门禁，已注释）：
async function login(page) {
  await page.goto("/");
  await page.locator(".auth-gate").getByRole("button",{name:"管理员登录",exact:true}).click();
  await page.getByLabel("用户名",{exact:false}).fill("synthetic.owner");
  await page.getByLabel("密码",{exact:false}).fill("Synthetic-Only-2026!");
  await page.getByRole("button",{name:"登录",exact:true}).click();
  await expect(page.locator(".chat__main")).toBeVisible();
}
*/
const login=loginSynthetic;
const go=(page,name)=>page.getByRole("navigation",{name:"主导航"}).getByRole("button",{name,exact:true}).click();
const field=(page,label)=>page.locator(".shell__content").getByLabel(label,{exact:false}).filter({visible:true}).and(page.locator("input,textarea,select"));
async function publish(page,source,body) {
  await field(page,"资料名称").fill(source);
  await field(page,"授权登记编号").fill("public-local-use");
  await field(page,"资料内容").fill(body);
  await field(page,"知识库版本").fill("public-"+randomUUID());
  const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith("/knowledge-bases")&&r.request().method()==="POST"),
    page.getByRole("button",{name:"发布知识库版本",exact:true}).click()]);
  expect(response.status()).toBe(201);
  return response.json();
}

test("知识增量保留旧资料并可显式移除",async({page},info)=>{
  await login(page);await go(page,"资料");
  const suffix=randomUUID().slice(0,8),first="公开发货-"+suffix,second="公开退货-"+suffix;
  const a=await publish(page,first,"公开合成发货规则：付款后二十四小时发货。"+suffix);
  const current=(await (await page.request.get("/api/v1/knowledge-bases?current_only=true")).json())[0];
  expect(current.published_at).toMatch(/(Z|[+-]\d{2}:\d{2})$/);
  expect(Math.abs(Date.parse(current.published_at)-Date.now())).toBeLessThan(10000);
  await expect(page.locator(".knowledge__retained")).toContainText(first);
  const b=await publish(page,second,"公开合成退货规则：签收后七天退货。"+suffix);
  expect(b.document_count).toBe(a.document_count+1);
  await expect(page.locator(".knowledge__retained")).toContainText(first);
  await expect(page.locator(".knowledge__retained")).toContainText(second);
  await page.locator(".knowledge__retained").getByLabel(first,{exact:true}).uncheck();
  // Remove the empty new-document row to publish only retained references.
  await page.getByRole("button",{name:"移除",exact:true}).click();
  await field(page,"知识库版本").fill("public-"+randomUUID());
  const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith("/knowledge-bases")&&r.request().method()==="POST"),
    page.getByRole("button",{name:"发布知识库版本",exact:true}).click()]);
  expect(response.status()).toBe(201);
  await expect(page.locator(".knowledge__retained")).not.toContainText(first);
  await page.screenshot({path:info.outputPath("knowledge-incremental.png")});
});
test("资料已提交时缓存维护失败可单独恢复",async({page})=>{
  await login(page);await go(page,"资料");
  let publications=0,maintenance=0;
  await page.route("**/api/v1/knowledge-bases",async route=>{
    if(route.request().method()!=="POST")return route.continue();
    publications++; const response=await route.fetch();const body=await response.json();
    await route.fulfill({response,json:{...body,cache_cleanup_state:"best_effort_failed"}});
  });
  await page.route("**/api/v1/knowledge-bases/cache-cleanup",async route=>{
    maintenance++; const response=await route.fetch();
    await route.fulfill({response});
  });
  await publish(page,"公开维护-"+randomUUID().slice(0,8),"公开合成维护规则："+randomUUID());
  await expect(page.getByText("资料已发布，缓存维护失败。重试维护即可，无需重新发布。")).toBeVisible();
  await page.getByRole("button",{name:"重试缓存维护",exact:true}).click();
  await expect(page.locator(".knowledge__cache-error")).toHaveCount(0);
  expect(publications).toBe(1);expect(maintenance).toBe(1);
});
test("缓存监控加载真实聚合状态",async({page},info)=>{
  await login(page);await go(page,"监控");
  await expect(page.getByText("缓存保护",{exact:true})).toBeVisible();
  await expect(page.getByText("本机内存",{exact:true})).toBeVisible();
  await expect(page.getByText("空值命中",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"刷新监控",exact:true}).click();
  await page.screenshot({path:info.outputPath("cache-monitor.png")});
});
test("反馈提交进入处理队列并标记解决",async({page},info)=>{
  await login(page);await go(page,"反馈");
  await page.getByRole("button",{name:"提交反馈",exact:true}).click();
  await expect(page.locator(".feedback__queue-item").first()).toBeVisible();
  await page.locator(".feedback__queue-item").first().getByRole("button",{name:"开始处理",exact:true}).click();
  await page.locator("#feedback-status").selectOption("in_review");
  await page.locator(".feedback__queue-item").first().getByRole("button",{name:"标记已解决",exact:true}).click();
  await page.locator("#feedback-status").selectOption("resolved");
  await expect(page.locator(".feedback__queue-item").first()).toContainText("已解决");
  await page.screenshot({path:info.outputPath("feedback-resolved.png")});
});
test("会话备份实际下载并在同账号恢复",async({page},info)=>{
  await login(page);
  await page.locator("#question-input").fill("系统有哪些功能？");
  await page.getByRole("button",{name:"发送问题",exact:true}).click();
  await expect(page.locator(".msg__answer")).toHaveCount(1);
  if (!(await page.locator(".chat__archive summary").isVisible())) await page.getByRole("button",{name:"打开会话列表",exact:true}).click();
  await page.locator(".chat__archive summary").click();
  const [file]=await Promise.all([page.waitForEvent("download"),page.getByRole("button",{name:"导出会话",exact:true}).click()]);
  const path=info.outputPath("public-history.json");await file.saveAs(path);
  const data=JSON.parse(await readFile(path,"utf8"));expect(data.format).toBe("qa-core-conversations-v1");
  await page.locator(".chat__archive input").setInputFiles(path);
  await expect(page.locator(".chat__session-row")).toHaveCount(2);
  await expect(page.locator(".msg__answer")).toHaveCount(1);
});
test("TXT 载入与文件格式选项保持可用",async({page})=>{
  await login(page);await go(page,"资料");
  await page.locator(".doc__file-label input").setInputFiles({name:"public.txt",mimeType:"text/plain",buffer:Buffer.from("公开合成文件预览正文")});
  await expect(field(page,"资料内容")).toHaveValue("公开合成文件预览正文");
  await expect(page.locator(".doc__file-label input")).toHaveAttribute("accept",".txt,.pdf,.docx,.xlsx");
});

test("PDF Word Excel 经真实本地解析进入可检查正文",async({page})=>{
  await login(page);await go(page,"资料");
  const script=String.raw`import os,io,zipfile,base64,json
from scripts.run_public_tests import public_test_environment
clean=public_test_environment(os.environ);os.environ.clear();os.environ.update(clean)
from app.office_documents import OfficeContent,render_pdf,render_xlsx
from app.schemas import OfficeTableResponse
c=OfficeContent(title="Public fixture",question="Public question",answer="Public synthetic operating policy",sources=[],tables=[OfficeTableResponse(title="Table",columns=["Name","Count"],rows=[["Public item",12]],total_rows=1)])
d=io.BytesIO()
with zipfile.ZipFile(d,"w") as z:
 z.writestr("word/document.xml",'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Public synthetic Word policy</w:t></w:r></w:p></w:body></w:document>')
print(json.dumps({k:base64.b64encode(v).decode() for k,v in {"pdf":render_pdf(c),"xlsx":render_xlsx(c),"docx":d.getvalue()}.items()}))`;
  const files=JSON.parse(execFileSync(python,["-c",script],{cwd:backend,encoding:"utf8"}));
  for (const format of ["pdf","docx","xlsx"]) {
    const response=page.waitForResponse(r=>r.url().endsWith("/knowledge-bases/file-preview"));
    await page.locator(".doc__file-label input").setInputFiles({name:"public."+format,mimeType:"application/octet-stream",buffer:Buffer.from(files[format],"base64")});
    expect((await response).status()).toBe(200);
    await expect(field(page,"资料内容")).toHaveValue(/Public/);
    expect(await field(page,"资料内容").inputValue()).toContain("Public");
  }
});
test("超过二十个知识版本可翻页且当前版本引用独立",async({page,context})=>{
  await login(page);
  let current=(await (await page.request.get("/api/v1/knowledge-bases?current_only=true")).json())[0];
  expect(current).toBeTruthy();
  const token=(await context.cookies()).find(item=>item.name==="qa_core_csrf").value;
  for(let index=0;index<21;index++){
    const response=await page.request.post("/api/v1/knowledge-bases",{headers:{"X-CSRF-Token":token},data:{
      version_key:"public-history-"+randomUUID(),base_version_id:current.knowledge_base_version_id,
      retained_document_version_ids:current.documents.map(item=>item.document_version_id),documents:[],
    }});
    expect(response.status()).toBe(201);
    current={...current,knowledge_base_version_id:(await response.json()).knowledge_base_version_id};
  }
  await go(page,"资料"); await expect(page.locator(".version")).toHaveCount(20);
  const first=await page.locator(".version__key").first().textContent();
  await page.getByRole("button",{name:"下一页",exact:true}).click();
  await expect(page.getByText("已发布记录 · 第 2 页")).toBeVisible();
  await expect(page.locator(".version__key").first()).not.toHaveText(first);
  await expect(page.locator(".knowledge__retained")).toBeVisible();
  await page.getByRole("button",{name:"上一页",exact:true}).click();
  await expect(page.locator(".version__key").first()).toHaveText(first);
});
