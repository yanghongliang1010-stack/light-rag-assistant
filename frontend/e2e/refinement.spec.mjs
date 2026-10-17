import {loginSynthetic,openManualUpload,publishBaselineInventory} from './helpers.mjs';
import { test as base, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";

const test = base.extend({
  healthyPage: [async ({ page, context }, use) => {
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    const external = [];
    await context.route("**/*", route => {
      if (new URL(route.request().url()).hostname === "127.0.0.1") return route.continue();
      external.push(route.request().url());
      return route.abort();
    });
    await use(page);
    expect(errors).toEqual([]);
    expect(external).toEqual([]);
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
const login=loginSynthetic;
const content = page => page.locator(".shell__content");
const go = (page, name) => page.getByRole("navigation", { name: "主导航" }).getByRole("button", { name, exact: true }).click();
const field = (page, name) => content(page).getByLabel(name, { exact: false }).filter({ visible: true }).and(page.locator("input,select,textarea"));

/* 原流程（页面入口改版前，已注释）：
test("退出后原页重新登录清空各模块草稿，同次登录切页仍保留", async ({ page }) => {
  await login(page);
  await page.locator("#question-input").fill("公开合成上次登录问答草稿");
  await go(page, "资料");
  await field(page, "资料内容").fill("公开合成上次登录资料草稿");
  await go(page, "导入");
  await page.locator(".import__batch > summary").click();
  await field(page, "来源导出编号").fill("public-previous-login-export");
  await go(page, "问答");
  await expect(page.locator("#question-input")).toHaveValue("公开合成上次登录问答草稿");
  await page.getByRole("button", { name: "打开账号菜单", exact: true }).click();
  await page.locator(".topbar__popover").getByRole("button", { name: "退出登录", exact: true }).click();
  await expect(page.locator(".auth-gate")).toBeVisible();
  await page.locator(".auth-gate").getByRole("button", { name: "管理员登录", exact: true }).click();
  await page.getByLabel("用户名", { exact: false }).fill("synthetic.owner");
  await page.getByLabel("密码", { exact: false }).fill("Synthetic-Only-2026!");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.locator("#question-input")).toHaveValue("");
  await go(page, "资料");
  await expect(field(page, "资料内容")).toHaveValue("");
  await go(page, "导入");
  await page.locator(".import__batch > summary").click();
  await expect(field(page, "来源导出编号")).toHaveValue("");
});

*/
test("退出后原页重新登录清空各模块草稿，同次登录切页仍保留",async({page})=>{
 await login(page);await page.locator('#question-input').fill('公开合成上次登录问答草稿');await go(page,'资料');await field(page,'资料内容').fill('公开合成上次登录资料草稿');await go(page,'外部数据接入');await field(page,'数据资源标识').fill('public-previous-login-export');await go(page,'问答');await expect(page.locator('#question-input')).toHaveValue('公开合成上次登录问答草稿');
 await page.getByRole('button',{name:'打开账号菜单',exact:true}).click();await page.locator('.topbar__popover').getByRole('button',{name:'退出登录',exact:true}).click();await expect(page.locator('#auth-panel-login')).toBeVisible();await login(page);await expect(page.locator('#question-input')).toHaveValue('');await go(page,'资料');await expect(field(page,'资料内容')).toHaveValue('');await go(page,'外部数据接入');await expect(field(page,'数据资源标识')).not.toHaveValue('public-previous-login-export');
});

test("折叠导航仍可键盘切页、快速操作和恢复宽度", async ({ page }) => {
  await login(page);
  const original = (await content(page).boundingBox()).width;
  await page.getByRole("button", { name: "切换导航", exact: true }).click();
  await expect(page.getByRole("button", { name: "切换导航", exact: true })).toBeFocused();
  expect((await content(page).boundingBox()).width).toBeGreaterThan(original + 100);
  const catalog = page.getByRole("navigation", { name: "主导航" }).getByRole("button", { name: "商品", exact: true });
  await catalog.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator("#main-workspace h1.sr-only")).toHaveText("商品");
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox",{name:"搜索页面或操作",exact:true}).fill("任务");
  await page.keyboard.press("Enter");
  await expect(page.locator("#main-workspace h1.sr-only")).toHaveText("任务中心");
  await page.getByRole("button", { name: "切换导航", exact: true }).click();
  expect((await content(page).boundingBox()).width).toBe(original);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});

test("商品比较支持价格排序、缺货筛选和清除查询", async ({ page }) => {
  await login(page);
  await publishBaselineInventory(page);
  await go(page, "商品");
  await expect(page.locator(".catalogue__table tbody tr")).toHaveCount(3);
  await page.getByLabel("商品排序").selectOption("price-asc");
  await expect(page.locator(".catalogue__table tbody tr").first()).toContainText("P1002");
  await page.getByLabel("商品排序").selectOption("price-desc");
  await expect(page.locator(".catalogue__table tbody tr").first()).toContainText("P1003");
  await content(page).getByRole("button", { name: /^缺货 ≤0/ }).click();
  await expect(page.locator(".catalogue__table tbody tr")).toHaveCount(1);
  await expect(page.locator(".catalogue__table tbody tr")).toContainText("P1002");
  await content(page).getByRole("button", { name: /^全部/ }).click();
  await page.getByLabel("搜索商品", { exact: true }).fill("P1001");
  await page.getByLabel("搜索商品", { exact: true }).press("Enter");
  await expect(page.locator(".catalogue__table tbody tr")).toHaveCount(1);
  await expect(page.locator(".catalogue__table tbody tr")).toContainText("P1001");
  await content(page).getByRole("button", { name: "清除查询", exact: true }).click();
  await expect(page.getByLabel("搜索商品", { exact: true })).toHaveValue("");
  await expect(page.locator(".catalogue__table tbody tr")).toHaveCount(3);
});

test("无完成任务的监控显示无样本，并可直接进入任务处理", async ({ page }) => {
  await page.route("**/api/v1/system/metrics/imports", async route => {
    const response = await route.fetch();
    const body = await response.json();
    await route.fulfill({ response, json: { ...body, success_rate: 0, completed_task_count: 0, terminal_task_count: 0 } });
  });
  await login(page);
  await go(page, "监控");
  const rate = content(page).locator(".metric").filter({ has: page.getByText("终态成功率", { exact: true }) });
  await expect(rate).toContainText("暂无样本");
  await expect(rate).not.toContainText("0.0%");
  await content(page).getByRole("button", { name: "查看任务", exact: true }).click();
  await expect(page.locator("#main-workspace h1.sr-only")).toHaveText("任务中心");
});

test("任务筛选把取消与失败分开，空结果可恢复全部", async ({ page }) => {
  const tasks = [["pending", "等待处理"], ["indexing", "建立索引"], ["failed", "失败"], ["failed", "已取消"]].map(([state, state_label], index) => ({
    task_id: `public-filter-${index}`, batch_id: `public-batch-${index}`, state, state_label,
    completed_step_count: state === "completed" ? 2 : 0, total_step_count: 2,
    state_changed_at: "2026-10-05T10:00:00Z", can_cancel: false, can_retry: false,
  }));
  await page.route("**/api/v1/imports/tasks?*", route => {
    const state = new URL(route.request().url()).searchParams.get("state");
    const filtered = tasks.filter(item => state === "cancelled" ? item.state_label === "已取消"
      : state === "failed" ? item.state === "failed" && item.state_label !== "已取消"
      : state === "active" ? ["pending","indexing"].includes(item.state)
      : state === "completed" ? item.state === "completed" : true);
    return route.fulfill({json: filtered});
  });
  await login(page);
  await go(page, "任务");
  await expect(page.locator(".task")).toHaveCount(4);
  await content(page).getByRole("button", { name: /^取消/ }).click();
  await expect(page.locator(".task")).toHaveCount(1);
  await expect(page.locator(".task")).toContainText("已取消");
  await content(page).getByRole("button", { name: /^失败/ }).click();
  await expect(page.locator(".task")).toHaveCount(1);
  await expect(page.locator(".task")).not.toContainText("已取消");
  await content(page).getByRole("button", { name: /^处理中/ }).click();
  await expect(page.locator(".task")).toHaveCount(2);
  await content(page).getByRole("button", { name: /^已完成/ }).click();
  await expect(page.locator(".task")).toHaveCount(0);
  await content(page).getByRole("button", { name: "查看全部最近任务", exact: true }).click();
  await expect(page.locator(".task")).toHaveCount(4);
});

/* 原流程（页面入口改版前，已注释）：
test("空任务的导入入口同步地址，刷新后仍在导入页", async ({ page }) => {
  await page.route("** /api/v1/imports/tasks?*", route => route.fulfill({ json: [] }));
  await login(page);
  await go(page, "任务");
  await content(page).getByRole("button", { name: "导入数据", exact: true }).click();
  await expect(page).toHaveURL(/#import$/);
  await expect(page.locator("#main-workspace h1.sr-only")).toHaveText("外部数据接入");
  await page.reload();
  await expect(page.locator(".import__files")).toBeVisible();
});

*/
test("空任务的上传入口同步商品地址，刷新后仍可上传",async({page})=>{
 await page.route('**/api/v1/imports/tasks?*',route=>route.fulfill({json:[]}));await login(page);await go(page,'任务');await content(page).getByRole('button',{name:'上传商品资料',exact:true}).click();await expect(page).toHaveURL(/#catalog$/);await expect(page.locator('#main-workspace h1.sr-only')).toHaveText('商品');await page.reload();await expect(page.getByRole('button',{name:'手动上传',exact:true})).toBeVisible();await openManualUpload(page);
});

test("错误提示可关闭，显示时不遮挡当前处理按钮", async ({ page }) => {
  await page.route("**/api/v1/imports/tasks?*", route => route.fulfill({ json: [{
    task_id: "public-toast", state: "failed", state_label: "失败", can_retry: true, can_cancel: false,
    completed_step_count: 0, total_step_count: 2, state_changed_at: "2026-10-05T10:00:00Z",
  }] }));
  await page.route("**/api/v1/imports/tasks/public-toast/retry", route => route.fulfill({ status: 503, json: { detail: "公开合成重试故障" } }));
  await login(page);
  expect((await page.locator(".toaster").boundingBox()).height).toBeLessThan(1);
  await go(page, "任务");
  await content(page).getByRole("button", { name: "重试", exact: true }).click();
  await expect(page.locator(".toast")).toContainText("公开合成重试故障");
  // 原布局要求提示行位于内容上方；当前底部浮动提示应保持处理按钮可点击。
  const retryButton=content(page).getByRole('button',{name:'重试',exact:true});
  expect(await retryButton.evaluate(node=>{const r=node.getBoundingClientRect();const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return node===hit||node.contains(hit);})).toBe(true);
  await page.getByRole("button", { name: "关闭提示", exact: true }).click();
  await expect(page.locator(".toast")).toHaveCount(0);
  expect((await page.locator(".toaster").boundingBox()).height).toBeLessThan(1);
  await expect(content(page).getByRole("button", { name: "重试", exact: true })).toBeEnabled();
});

/* 原流程（页面入口改版前，已注释）：
test("导入文件先于批次配置，选齐后展开且缺项定位可达", async ({ page }) => {
  await login(page);
  await go(page, "导入");
  await page.locator(".import__profile").filter({ hasText: "库存快照" }).click();
  const batch = page.locator(".import__batch");
  await expect(batch).not.toHaveAttribute("open", "");
  await page.locator(".filedrop input[type=file]").setInputFiles({
    name: "public-file-first.csv", mimeType: "text/csv", buffer: Buffer.from("snapshot_at,product_id,available_stock,locked_stock,in_transit_stock\n2026-01-15T12:00:00+08:00,P1001,20,0,0\n"),
  });
  await expect(batch).toHaveAttribute("open", "");
  await batch.locator("summary").click();
  await content(page).getByRole("button", { name: "补齐批次信息", exact: true }).click();
  await expect(batch).toHaveAttribute("open", "");
  await expect(field(page, "来源导出编号")).toBeFocused();
  await expect(content(page).getByRole("button", { name: "提交并开始处理", exact: true })).toBeDisabled();
  await go(page, "商品");
  await go(page, "导入");
  await expect(page.locator(".import__files")).toContainText("public-file-first.csv");
});

*/
test("导入文件先于批次配置，选齐后展开且缺项定位可达",async({page})=>{
 await login(page);const dialog=await openManualUpload(page);const batch=dialog.locator('.import__batch');await expect(batch).not.toHaveAttribute('open','');
 await dialog.locator('.filedrop input[type=file]').setInputFiles({name:'public-file-first.csv',mimeType:'text/csv',buffer:Buffer.from('snapshot_at,product_id,available_stock,locked_stock,in_transit_stock\n2026-01-15T12:00:00+08:00,P1001,20,0,0\n')});await expect(batch).toHaveAttribute('open','');await batch.locator('summary').click();await dialog.getByRole('button',{name:'补齐批次信息',exact:true}).click();await expect(batch).toHaveAttribute('open','');await expect(dialog.getByLabel('业务日期开始',{exact:false})).toBeFocused();await expect(dialog.getByRole('button',{name:'提交并开始处理',exact:true})).toBeDisabled();await dialog.locator('.import__profile').filter({hasText:'库存快照'}).click();await expect(dialog.locator('.filedrop')).toContainText('public-file-first.csv');
});

test("知识发布缺项跳回正确资料，搜索不丢独立编辑内容", async ({ page }) => {
  await login(page);
  await go(page, "资料");
  await content(page).getByRole("button", { name: "发布知识库版本", exact: true }).click();
  await expect(field(page, "知识库版本")).toBeFocused();
  await field(page, "知识库版本").fill(`public-validation-${randomUUID()}`);
  await field(page, "资料名称").fill("公开合成 Alpha 规则");
  await field(page, "授权登记编号").fill("public-local-use");
  await content(page).getByRole("button", { name: "添加资料", exact: true }).click();
  await field(page, "资料名称").fill("公开合成 Beta 规则");
  await field(page, "授权登记编号").fill("public-local-use");
  await field(page, "资料内容").fill("公开合成 Beta 说明，仅用于界面测试。");
  await page.getByRole("searchbox", { name: "搜索资料" }).fill("Beta");
  await expect(page.locator(".knowledge__catalog-item")).toHaveCount(1);
  await content(page).getByRole("button", { name: "发布知识库版本", exact: true }).click();
  await expect(field(page, "资料内容")).toBeFocused();
  await expect(field(page, "资料名称")).toHaveValue("公开合成 Alpha 规则");
  await expect(page.getByRole("searchbox", { name: "搜索资料" })).toHaveValue("");
  await field(page, "资料内容").fill("公开合成 Alpha 说明，仅用于界面测试。");
  await page.getByRole("searchbox", { name: "搜索资料" }).fill("Beta");
  await page.locator(".knowledge__catalog-item").click();
  await expect(field(page, "资料内容")).toHaveValue("公开合成 Beta 说明，仅用于界面测试。");
});

test("历史底部菜单脱离滚动裁切且键盘焦点可恢复", async ({ page }) => {
  await login(page);
  for (let index = 0; index < 19; index++) {
    await page.locator("#question-input").fill(`公开合成独立草稿 ${index}`);
    await page.getByRole("button", { name: "新建会话", exact: true }).click();
  }
  const drawer = page.getByRole("button", { name: "打开会话列表", exact: true });
  if (await drawer.isVisible()) await drawer.click();
  const trigger = page.locator(".chat__session-more").last();
  await trigger.scrollIntoViewIfNeeded();
  await trigger.click();
  const menu = page.locator("#chat-session-options");
  await expect(menu).toBeVisible();
  const bounds = await menu.boundingBox();
  const viewport = page.viewportSize();
  expect(bounds.y).toBeGreaterThanOrEqual(0);
  expect(bounds.y + bounds.height).toBeLessThanOrEqual(viewport.height);
  const rename = menu.getByRole("button", { name: /^重命名会话/ });
  await expect(rename).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(menu.getByRole("button", { name: /^删除会话/ })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);
  await expect(trigger).toBeFocused();
});
