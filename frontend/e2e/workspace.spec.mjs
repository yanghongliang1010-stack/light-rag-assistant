import {loginSynthetic,openManualUpload} from './helpers.mjs';
import { test as base, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";

// Every test gets a fresh browser context; server-side writes use unique public data.
const test = base.extend({
  healthyPage: [async ({ page, context }, use) => {
    const errors = [];
    const externalRequests = [];
    page.on("pageerror", error => errors.push(error.message));
    await context.route("**/*", route => {
      const url = new URL(route.request().url());
      if (url.hostname === "127.0.0.1") return route.continue();
      externalRequests.push(url.href);
      return route.abort();
    });
    await use(page);
    expect(errors, "application JavaScript errors").toEqual([]);
    expect(externalRequests, "automatic requests to external origins").toEqual([]);
    await expect(page.locator("vite-error-overlay")).toHaveCount(0);
  }, { auto: true }],
});

const content = page => page.locator(".shell__content");
const field = (page, name) => content(page).getByLabel(name, { exact: false }).filter({ visible: true }).and(page.locator("input,select,textarea"));
const go = async (page, name) => {
  // 原导航逐个点击全部 studio 二级菜单；新布局在智能体内切换页签。
  if(['工作流','运行','发布','评测'].includes(name)) {
    await page.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:'智能体',exact:true}).click();
    await page.locator('.studio').getByRole('button',{name,exact:true}).click();
  } else await page.getByRole("navigation", { name: "主导航" }).getByRole("button", { name, exact: true }).click();
  await expect(content(page)).toBeVisible();
};
const action = async (page, button, suffix) => {
  const [response] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith(suffix) && response.request().method() === "POST"),
    button.click(),
  ]);
  expect(response.ok(), `POST ${suffix} returned ${response.status()}`).toBeTruthy();
  return response;
};
/* 原登录助手（旧内联门禁，已注释）：
async function login(page) {
  await page.goto("/");
  await expect(page.locator("#auth-panel-login")).toBeVisible();
  await page.getByLabel("用户名", { exact: false }).fill("synthetic.owner");
  await page.getByLabel("密码", { exact: false }).fill("Synthetic-Only-2026!");
  await action(page, page.getByRole("button", { name: "登录工作台", exact: true }), "/auth/login");
  await expect(page.locator(".chat__main")).toBeVisible();
}
*/
const login=loginSynthetic;
async function send(page, question) {
  const previous = await page.locator(".msg__answer").count();
  await page.locator("#question-input").fill(question);
  await action(page, page.getByRole("button", { name: "发送问题", exact: true }), "/chat/stream");
  await expect(page.locator(".msg__answer")).toHaveCount(previous + 1);
}

test("登录保护、错误密码恢复、CSRF 与退出", async ({ page }) => {
  await page.goto("/");
  expect((await page.request.get("/api/v1/products")).status()).toBe(401);
  await page.locator("#auth-panel-login").getByLabel("用户名", { exact: false }).fill("synthetic.owner");
  await page.locator("#auth-panel-login").getByLabel("密码", { exact: false }).fill("Wrong-Synthetic-Password!");
  const [rejected] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith("/auth/login")),
    page.getByRole("button", { name: "登录工作台", exact: true }).click(),
  ]);
  expect(rejected.status()).toBe(401);
  await page.locator("#auth-panel-login").getByLabel("密码", { exact: false }).fill("Synthetic-Only-2026!");
  await action(page, page.getByRole("button", { name: "登录工作台", exact: true }), "/auth/login");
  await expect(page.locator(".shell")).toBeVisible();
  expect((await page.request.put("/api/v1/auth/profile/preferences", { data: { theme: "light", language: "system" } })).status()).toBe(403);
  await page.getByRole("button", { name: "打开账号菜单" }).click();
  await page.locator(".topbar__popover").getByRole("button", { name: "退出登录", exact: true }).click();
  await expect(page.locator("#auth-panel-login")).toBeVisible();
  await expect(page.locator(".chat__main")).toHaveCount(0);
  expect((await page.request.get("/api/v1/products")).status()).toBe(401);
});

test("问答、续问、来源、反馈和刷新保留", async ({ page }) => {
  await login(page);
  await send(page, "P1001 的库存和价格是多少？");
  await expect(page.locator(".msg__evidence")).toBeVisible();
  await page.locator(".msg__evidence summary").click();
  await expect(page.locator(".evidence")).toBeVisible();
  await send(page, "它的库存是多少？");
  await page.locator(".msg__evidence summary").last().click();
  await expect(page.locator(".chat__context-note").last()).toContainText("P1001");
  await action(page, page.getByRole("button", { name: "有帮助", exact: true }).last(), "/feedback");
  await expect(page.getByText("反馈已提交。", { exact: true }).first()).toBeVisible();
  await page.reload();
  await expect(page.locator(".msg__answer")).toHaveCount(2);
  if (await page.locator(".chat__sessions").isHidden()) await page.locator(".chat__history-toggle").click();
  await page.getByRole("button", { name: "新建会话", exact: true }).last().click();
  await expect(page.locator(".msg__answer")).toHaveCount(0);
  await expect(page.locator(".chat__session-row")).toHaveCount(2);
});

test("商品查询失败恢复及跨页面草稿保持", async ({ page }) => {
  await login(page);
  await go(page, "资料");
  await field(page, "资料内容").fill("公开合成未提交草稿");
  await go(page, "商品");
  await page.route("**/api/v1/products?keyword=BROKEN", route => route.fulfill({ status: 200, contentType: "text/html", body: "<html>synthetic malformed response</html>" }));
  await field(page, "搜索商品").fill("BROKEN");
  await content(page).getByRole("button", { name: "查询", exact: true }).click();
  await expect(content(page)).toContainText("格式异常");
  await page.unroute("**/api/v1/products?keyword=BROKEN");
  await field(page, "搜索商品").fill("P1002");
  await content(page).getByRole("button", { name: "查询", exact: true }).click();
  await expect(page.locator(".catalogue__table tbody tr")).toHaveCount(1);
  await expect(page.locator(".catalogue__table tbody tr")).toContainText("P1002");
  await go(page, "资料");
  await expect(field(page, "资料内容")).toHaveValue("公开合成未提交草稿");
});

test("知识发布失败保留输入、重试和数据库版本记录", async ({ page }) => {
  await login(page);
  await go(page, "资料");
  const id = randomUUID();
  await field(page, "资料名称").fill(`public-guide-${id}`);
  await field(page, "授权登记编号").fill("public-synthetic-authorization");
  await field(page, "资料内容").fill(`公开合成售后规则 ${id}。退换货请核对规则与购买日期。`);
  await field(page, "知识库版本").fill(`public-kb-${id}`);
  await page.route("**/knowledge-bases/duplicates", route => route.fulfill({ status: 503, json: { detail: "合成发布故障，请重试" } }));
  await content(page).getByRole("button", { name: "发布知识库版本", exact: true }).click();
  await expect(content(page)).toContainText("合成发布故障");
  await expect(field(page, "资料内容")).toHaveValue(new RegExp(id));
  await expect(content(page).getByRole("button", { name: "发布知识库版本", exact: true })).toBeEnabled();
  await page.unroute("**/knowledge-bases/duplicates");
  await action(page, content(page).getByRole("button", { name: "发布知识库版本", exact: true }), "/knowledge-bases");
  await expect(content(page)).toContainText(`已发布 public-kb-${id}`);
  await expect(page.locator(".knowledge__versions")).toContainText(`public-kb-${id}`);
  await expect(field(page, "资料内容")).toHaveValue("");
});

/* 原流程（页面入口改版前，已注释）：
test("CSV 预检、批次补全、实际 Worker 完成和任务自动更新", async ({ page }) => {
  await login(page);
  await go(page, "导入");
  await page.locator(".import__profile").filter({ hasText: "库存快照" }).click();
  await page.locator(".filedrop input[type=file]").setInputFiles({ name: "public-inventory.csv", mimeType: "text/csv", buffer: Buffer.from(`snapshot_at,product_id,available_stock,locked_stock,in_transit_stock\n2026-01-15T12:00:00+08:00,P1001,${Math.floor(Math.random() * 900000) + 100},2,4\n`) });
  await action(page, content(page).getByRole("button", { name: "预检映射与质量", exact: true }), "/imports/preview");
  await expect(page.locator(".preview__verdict")).toContainText("预检通过");
  await expect(content(page).getByRole("button", { name: "提交并开始处理", exact: true })).toBeDisabled();
  await field(page, "来源导出编号").fill(`public-${randomUUID()}`);
  await field(page, "授权登记编号").fill("public-synthetic-authorization");
  await field(page, "业务日期开始").fill("2026-01-15");
  await field(page, "业务日期结束").fill("2026-01-15");
  await expect(content(page).getByRole("button", { name: "提交并开始处理", exact: true })).toBeEnabled();
  const response = await action(page, content(page).getByRole("button", { name: "提交并开始处理", exact: true }), "/imports");
  const task = await response.json();
  await expect(page).toHaveURL(/#tasks$/);
  await expect(page.locator(".task").filter({ hasText: task.task_id }).locator(".task__head h3")).toHaveText("已完成", { timeout: 20000 });
});

*/
test("CSV 预检、批次补全、实际 Worker 完成和任务自动更新", async ({page})=>{
 await login(page);const dialog=await openManualUpload(page);
 await dialog.locator('.filedrop input[type=file]').setInputFiles({name:'public-inventory.csv',mimeType:'text/csv',buffer:Buffer.from(`snapshot_at,product_id,available_stock,locked_stock,in_transit_stock\n2026-01-15T12:00:00+08:00,P1001,${Math.floor(Math.random()*900000)+100},2,4\n`)});
 await action(page,dialog.getByRole('button',{name:'预检映射与质量',exact:true}),'/imports/preview');
 await expect(dialog).toContainText('文件预检通过');await expect(dialog.getByRole('button',{name:'提交并开始处理',exact:true})).toBeDisabled();
 await dialog.getByLabel('业务日期开始',{exact:false}).fill('2026-01-15');
 const response=await action(page,dialog.getByRole('button',{name:'提交并开始处理',exact:true}),'/imports');const task=await response.json();
 await expect(dialog.getByText('文件已发布',{exact:true})).toBeVisible({timeout:20000});await dialog.getByRole('button',{name:'关闭',exact:true}).click();await go(page,'任务');
 await expect(page.locator('.task').filter({hasText:task.task_id}).locator('.task__head h3')).toHaveText('已完成',{timeout:20000});
});

/* 原流程（页面入口改版前，已注释）：
test("连接计划可以保存并明确显示待授权状态", async ({ page }) => {
  await login(page);
  await go(page, "导入");
  await content(page).getByRole("tab", { name: /外部系统/ }).click();
  await content(page).getByLabel("查找系统").fill("飞书");
  await page.locator(".import__connector").first().click();
  const name = `public-plan-${randomUUID()}`;
  await field(page, "连接名称").fill(name);
  await field(page, "数据资源标识").fill("public_inventory_table");
  await field(page, "授权登记编号").fill("public-synthetic-authorization");
  await action(page, content(page).getByRole("button", { name: "保存连接草稿", exact: true }), "/imports/connector-drafts");
  await expect(content(page)).toContainText(name);
  await expect(content(page)).toContainText("连接计划");
});

*/
test("连接计划可以保存并明确显示待授权状态",async({page})=>{
 await login(page);await go(page,'外部数据接入');await field(page,'搜索外部系统').fill('飞书');await page.locator('.external__providers button').first().click();const name='public-plan-'+randomUUID();
 await field(page,'连接名称').fill(name);await field(page,'数据资源标识').fill('public_inventory_table');await field(page,'授权登记编号').fill('public-synthetic-authorization');
 await action(page,content(page).getByRole('button',{name:'保存连接',exact:true}),'/external/connections');const row=page.locator('.external__connections article').filter({hasText:name});
 await expect(row).toContainText('待授权');await row.getByRole('button',{name:'测试连接',exact:true}).click();await expect(row).toContainText('适配器与授权尚未配置');await expect(row.getByRole('button',{name:'开始同步',exact:true})).toBeDisabled();
});

test("智能体与工作流草稿校验、创建和版本记录", async ({ page }) => {
  await login(page);
  for (const name of ["智能体", "工作流"]) {
    await go(page, name);
    await content(page).getByRole("button", { name: "维护草稿", exact: true }).first().click();
    const editor = name === "工作流" ? page.locator(".workflow__draft").first() : content(page);
    const version = `v${Date.now()}`;
    await editor.getByLabel("新草稿版本", { exact: false }).fill(version);
    await editor.getByRole("button", { name: "校验草稿", exact: true }).click();
    await expect(editor).toContainText("校验通过");
    await action(page, editor.getByRole("button", { name: "创建草稿", exact: true }), "/drafts");
    await expect(content(page)).toContainText("草稿已创建");
    await expect(content(page)).toContainText(version);
  }
});

test("工作流目录按依赖关系串联节点并显示并行汇合", async ({ page }) => {
  await login(page);
  await go(page, "工作流");
  await expect(page.locator(".workflow-flow")).toHaveCount(9);
  const workflow = page.locator(".workflow").filter({ hasText: "混合证据分析流" });
  const graph = workflow.locator(".workflow-flow");
  await expect(graph).toBeVisible();
  await expect(graph.locator(".workflow-flow__node")).toHaveCount(6);
  /* 旧布局：并行节点横向并排，串行阶段按视觉行分组。
  await expect(graph.locator(".workflow-flow__row")).toHaveCount(3);
  await expect(graph.locator(".workflow-flow__row--parallel .workflow-flow__node")).toHaveCount(2);
  */
  await expect(graph.locator(".workflow-flow__column")).toHaveCount(5);
  await expect(graph.locator(".workflow-flow__column--parallel .workflow-flow__node")).toHaveCount(2);
  await expect(graph.locator(".workflow-flow__edge")).toHaveCount(6);
  await expect(graph).toContainText("箭头表示前置依赖");
  const edgeLengths = await graph.locator(".workflow-flow__edge").evaluateAll((paths) =>
    paths.map((path) => path.getTotalLength()),
  );
  expect(edgeLengths.every((length) => length > 0)).toBe(true);

  /* 旧位置判断：并行节点在同一行左右排列。
  const branchNodes = await graph.locator(".workflow-flow__row--parallel .workflow-flow__node").evaluateAll((nodes) =>
    nodes.map((node) => {
      const rect = node.getBoundingClientRect();
      return { x: rect.x, y: rect.y, right: rect.right, bottom: rect.bottom };
    }),
  );
  expect(branchNodes[0].right).toBeLessThan(branchNodes[1].x);
  expect(Math.abs(branchNodes[0].y - branchNodes[1].y)).toBeLessThan(2);
  */
  const branchNodes = await graph.locator(".workflow-flow__column--parallel .workflow-flow__node").evaluateAll((nodes) =>
    nodes.map((node) => {
      const rect = node.getBoundingClientRect();
      return { x: rect.x, y: rect.y, right: rect.right, bottom: rect.bottom };
    }),
  );
  expect(Math.abs(branchNodes[0].x - branchNodes[1].x)).toBeLessThan(2);
  expect(branchNodes[0].bottom).toBeLessThan(branchNodes[1].y);
  const canvas = graph.locator(".workflow-flow__canvas");
  expect(await canvas.evaluate((node) => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(1);
});

test("工作流门禁、批准、灰度和回滚", async ({ page }, testInfo) => {
  await login(page);
  await go(page, "工作流");
  const workflow = page.locator(".workflow").nth(testInfo.project.name === "desktop-1024" ? 1 : 0);
  await workflow.getByRole("button", { name: "维护草稿", exact: true }).click();
  const version = `v${Date.now()}`;
  await workflow.getByLabel("新草稿版本", { exact: false }).fill(version);
  await action(page, workflow.getByRole("button", { name: "创建草稿", exact: true }), "/drafts");
  await expect(workflow).toContainText("草稿已创建");
  const history = workflow.locator(".workflow__history");
  const baseline = history.getByRole("button", { name: "登记稳定基线", exact: true }).first();
  await expect(baseline).toBeVisible();
  await action(page, baseline, "/release-baseline");
  const candidate = history.locator(".version").filter({ hasText: version }).getByRole("button", { name: "创建发布候选", exact: true });
  const created = await action(page, candidate, "/release-candidates");
  const body = await created.json();
  await go(page, "发布");
  const row = page.locator(".candidate").filter({ hasText: version });
  for (const label of ["执行 G1–G4", "提交人工批准", "管理员批准", "推进至 10% 灰度", "回滚到稳定版本"]) {
    const button = row.getByRole("button", { name: label, exact: true });
    await expect(button).toBeEnabled();
    const [response] = await Promise.all([
      page.waitForResponse(r => r.url().includes(`/releases/${body.release_id}/`) && r.request().method() === "POST"), button.click(),
    ]);
    expect(response.ok(), label).toBeTruthy();
  }
  await expect(row).toContainText("已回滚");
});

test("实际运行记录详情与评测基线", async ({ page }) => {
  await login(page);
  await send(page, "P1002 的库存和价格是多少？");
  await go(page, "运行");
  await content(page).getByRole("button", { name: "查看步骤详情", exact: true }).first().click();
  await expect(page.locator(".run__detail .steps")).toBeVisible();
  await go(page, "评测");
  await expect(content(page)).toContainText("全部形态达标");
});

test("监控逐项显示依赖故障，API 指标故障不会抹掉健康详情", async ({ page }, testInfo) => {
  await login(page);
  await page.route("**/health/ready", route => route.fulfill({ status: 503, json: {
    status: "not_ready", environment: "pilot", profile: "pilot_operations", components: [
      { name: "database", state: "READY", required: true, reason: "合成数据库正常" },
      { name: "redis", state: "READY", required: true, reason: "合成队列正常" },
      { name: "worker", state: "UNAVAILABLE", required: true, reason: "合成 Worker 心跳超时，请重启 Worker" },
      { name: "external_ai", state: "NOT_VERIFIED", required: false, reason: "未进行模型调用" },
    ],
  } }));
  await page.route("**/metrics/api", route => route.fulfill({ status: 503, json: { detail: "合成 API 指标暂不可用" } }));
  await go(page, "监控");
  await expect(page.locator(".dash__dependencies")).toContainText("合成 Worker 心跳超时");
  await expect(page.locator(".dash__section").first().locator(".section__aside")).toHaveText("读取失败");
  await expect(content(page)).toContainText("合成 API 指标暂不可用");
  await page.screenshot({ path: testInfo.outputPath("monitor-worker-failure.png") });
  await go(page, "任务");
  await expect(page.locator(".tasks__readiness")).toContainText("导入 Worker");
  await page.unroute("**/health/ready");
  await page.unroute("**/metrics/api");
  await go(page, "监控");
  await content(page).getByRole("button", { name: "刷新监控", exact: true }).click();
  await expect(page.locator(".dash__grid .metric").first()).toContainText("已就绪");
});

test("账号偏好保存、刷新恢复和分类反馈", async ({ page }) => {
  await login(page);
  await go(page, "反馈");
  await field(page, "问题分类").selectOption("ui");
  await action(page, content(page).getByRole("button", { name: "提交反馈", exact: true }), "/feedback");
  await page.getByRole("button", { name: "打开账号菜单" }).click();
  await page.locator(".topbar__popover").getByRole("button", { name: "个人中心", exact: true }).click();
  await content(page).getByRole("button", { name: "界面偏好", exact: true }).click();
  const currentTheme = await page.locator('.profile__theme-option.is-active').innerText();
  const targetTheme = currentTheme === '暮色 · 铜与玉' ? '日光 · 暖色' : '暮色 · 铜与玉';
  await content(page).getByRole("button", { name: targetTheme, exact: true }).click();
  const [saved] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith("/profile/preferences") && response.request().method() === "PUT"),
    content(page).getByRole("button", { name: "保存偏好", exact: true }).click(),
  ]);
  expect(saved.ok()).toBeTruthy();
  await expect(page.getByText("个人偏好已保存。", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.locator(".profile__content")).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-theme", targetTheme.startsWith('暮色') ? "dark" : "light");
});

test("两种暖色主题的电脑页面布局与导航互不遮挡", async ({ page }, testInfo) => {
  test.setTimeout(120000); // 两主题逐模块巡检，单个布局与交互断言仍保留原门禁。
  await login(page);
  for (const theme of ["浅色工作台", "深色工作台"]) {
    await page.getByRole("button", { name: "选择界面主题", exact: true }).click();
    await page.getByRole("button", { name: theme, exact: true }).click();
    for (const name of ["问答", "商品", "资料", "外部数据接入", "任务", "智能体", "工作流", "运行", "发布", "评测", "监控", "反馈"]) {
      await go(page, name);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${theme}/${name} horizontal overflow`).toBeTruthy();
      const collisions = await page.locator(".shell__content").evaluate(node => {
        const frame = node.getBoundingClientRect();
        return [...node.querySelectorAll("button,input,select,textarea")].filter(item => {
          if (item.closest('details:not([open])') || (item.checkVisibility && !item.checkVisibility())) return false;
          const style = getComputedStyle(item);
          if (item.classList.contains("sr-only") || style.opacity === "0" || style.visibility === "hidden" || style.pointerEvents === "none") return false;
          const r = item.getBoundingClientRect();
          if (!r.width || !r.height || r.top < frame.top || r.bottom > frame.bottom || r.left < frame.left || r.right > frame.right) return false;
          const x = (r.left + r.right) / 2, y = (r.top + r.bottom) / 2;
          for (let parent = item.parentElement; parent && parent !== node; parent = parent.parentElement) {
            const clipped = getComputedStyle(parent), box = parent.getBoundingClientRect();
            if (['auto','scroll','hidden','clip'].includes(clipped.overflowX) && (x < box.left || x > box.right)) return false;
            if (['auto','scroll','hidden','clip'].includes(clipped.overflowY) && (y < box.top || y > box.bottom)) return false;
          }
          const hit = document.elementFromPoint(x, y);
          return hit && hit !== item && !item.contains(hit);
        }).map(item => item.textContent || item.getAttribute("aria-label"));
      });
      expect(collisions, `${theme}/${name} blocked controls`).toEqual([]);
      if (name === '智能体') {
        const agents = page.locator('.agents__item');
        for (let i = 0; i < await agents.count(); i++) {
          const label = await agents.nth(i).locator('strong').innerText();
          await agents.nth(i).click();
          await expect(page.locator('.agents__detail-head h3')).toHaveText(label);
        }
      }
    }
  }
  await go(page, "监控");
  await page.screenshot({ path: testInfo.outputPath("desktop-monitor.png") });
});

const showHistory = async page => {
  if (await page.locator('.chat__sessions').isHidden()) await page.getByRole('button', { name: '打开会话列表', exact: true }).click();
  await expect(page.locator('.chat__sessions')).toBeVisible();
};
const newConversation = async page => {
  await showHistory(page);
  await page.getByRole('button', { name: '新建会话', exact: true }).filter({ visible: true }).click();
};
const completeChat = (route, answer) => route.fulfill({ status: 200, contentType: 'text/event-stream', body: `event: complete\ndata: ${JSON.stringify({ answer, answer_mode: 'controlled_fact', sources: [] })}\n\n` });
const holdChats = async page => {
  const held = [];
  await page.route('**/chat/stream', route => { held.push({ route, payload: route.request().postDataJSON() }); });
  return held;
};
const submitHeldQuestion = async (page, held, question) => {
  const expected = held.length + 1;
  await page.locator('#question-input').fill(question);
  await page.getByRole('button', { name: '发送问题', exact: true }).click();
  await expect.poll(() => held.length).toBe(expected);
};
const runCommand = async (page, name) => {
  // 原顶部按钮入口改为统一快捷键。
  await page.keyboard.press('Control+k');
  await page.getByRole('combobox', { name: '搜索页面或操作' }).fill(name);
  await page.getByRole('option', { name: new RegExp(name) }).click();
};

test('后台回答只更新原会话，独立草稿、重命名和历史检索可恢复', async ({ page }, testInfo) => {
  await login(page);
  const held = await holdChats(page);
  const firstQuestion = '公开会话 A 的问题';
  await submitHeldQuestion(page, held, firstQuestion);
  await newConversation(page);
  await page.locator('#question-input').fill('会话 B 未提交的草稿');
  await completeChat(held[0].route, '公开合成后台回答：可检索的独特词。');
  await expect(page.locator('.msg__answer')).toHaveCount(0);
  await expect(page.locator('#question-input')).toHaveValue('会话 B 未提交的草稿');
  await showHistory(page);
  await page.getByRole('button', { name: `打开会话：${firstQuestion}`, exact: true }).click();
  await expect(page.locator('.msg__answer')).toContainText('可检索的独特词');
  await showHistory(page);
  await page.getByRole('button', { name: `会话操作：${firstQuestion}`, exact: true }).click();
  await page.getByRole('button', { name: `重命名会话：${firstQuestion}`, exact: true }).click();
  await page.getByRole('textbox', { name: '会话名称', exact: true }).fill('公开重命名会话');
  await page.getByRole('button', { name: '保存会话名称', exact: true }).click();
  await page.getByPlaceholder('搜索会话', { exact: true }).fill('独特词');
  await expect(page.locator('.chat__session-row')).toHaveCount(1);
  await page.getByPlaceholder('搜索会话', { exact: true }).fill('');
  await page.getByRole('button', { name: '打开会话：新会话', exact: true }).click();
  await expect(page.locator('#question-input')).toHaveValue('会话 B 未提交的草稿');
  await page.reload();
  await expect(page.locator('#question-input')).toHaveValue('会话 B 未提交的草稿');
  await showHistory(page);
  await expect(page.getByRole('button', { name: '打开会话：公开重命名会话', exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('chat-history.png') });
});

test('停止后重试使用新请求，旧回答不覆盖新回答且取消不锁住输入', async ({ page }) => {
  await login(page);
  const held = await holdChats(page);
  await submitHeldQuestion(page, held, '公开停止与重试问题');
  const cancelled = page.waitForResponse(r => r.url().includes('/cancel') && r.request().method() === 'POST');
  await page.getByRole('button', { name: '停止回答', exact: true }).click();
  await cancelled;
  await expect(page.locator('.msg__answer')).toHaveText('已停止回答。');
  await content(page).getByRole('button', { name: '重试', exact: true }).click();
  await expect.poll(() => held.length).toBe(2);
  expect(held[1].payload.client_turn_id).not.toBe(held[0].payload.client_turn_id);
  expect(held[1].payload.session_id).toBe(held[0].payload.session_id);
  await completeChat(held[0].route, '旧的已取消回答').catch(() => {});
  await expect(page.getByRole('button', { name: '停止回答', exact: true })).toBeVisible();
  await completeChat(held[1].route, '重试后的公开回答');
  await expect(page.locator('.msg__answer')).toHaveCount(1);
  await expect(page.locator('.msg__answer')).toHaveText('重试后的公开回答');
  await page.locator('#question-input').fill('下一轮公开问题');
  await expect(page.getByRole('button', { name: '发送问题', exact: true })).toBeEnabled();
});

test('中文输入法和换行不误发，Markdown 表格代码与复制排版可用', async ({ page, context }, testInfo) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await login(page);
  const held = await holdChats(page);
  const input = page.locator('#question-input');
  await input.fill('公开中文问题');
  await input.evaluate(node => node.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', isComposing: true, bubbles: true })));
  await input.press('Shift+Enter');
  expect(held).toHaveLength(0);
  await expect(input).toHaveValue('公开中文问题\n');
  await input.press('Enter');
  await expect.poll(() => held.length).toBe(1);
  const markdown = '# 公开合成答复\n\n正文包含 **重点** 与 `库存`。\n\n1. 核对日期\n2. 查看记录\n\n| 商品 | 库存 |\n|:--|--:|\n| P1001 | 42 |\n\n```js\nconst stock = 42;\n```\n\n<script>window.qaUnsafe = true</script>\n\n![合成图片](https://example.invalid/image.png)\n\n[无效链接](javascript:alert(1))';
  await completeChat(held[0].route, markdown);
  const answer = page.locator('.answer-content');
  await expect(answer.getByRole('heading', { name: '公开合成答复', exact: true })).toBeVisible();
  await expect(answer.locator('ol li')).toHaveCount(2);
  expect(await answer.locator('ol li').first().evaluate(node => getComputedStyle(node).listStyleType)).toBe('decimal');
  await expect(answer.locator('table')).toContainText('42');
  await expect(answer.locator('pre code')).toHaveText('const stock = 42;');
  await expect(answer.locator('script,img,a[href^="javascript:"]')).toHaveCount(0);
  expect(await page.evaluate(() => window.qaUnsafe)).toBeUndefined();
  await page.getByRole('button', { name: '复制代码', exact: true }).click();
  await expect(page.getByRole('button', { name: '代码已复制', exact: true })).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe('const stock = 42;');
  await page.getByRole('button', { name: '复制回答', exact: true }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(markdown);
  await newConversation(page);
  await submitHeldQuestion(page, held, '帮我整理今天的库存报告');
  await completeChat(held[1].route, '## 库存报告\n\n已汇总本次库存快照，以下是公开合成数据。\n\n| 商品 | 可用库存 | 锁定库存 |\n|:--|--:|--:|\n| P1001 · 咖啡杯 | 42 | 2 |\n| P1002 · 茶杯 | 68 | 4 |\n\n**可用库存合计：110 件。**\n\n### 核对步骤\n\n1. 确认快照日期。\n2. 核对商品编号和库存数量。\n3. 在「任务」中查看导入结果。');
  await expect(page.locator('.msg__answer')).toContainText('可用库存合计');
  for (const theme of ['浅色工作台', '深色工作台']) {
    await page.getByRole('button', { name: '选择界面主题', exact: true }).click();
    await page.getByRole('button', { name: theme, exact: true }).click();
    await page.screenshot({ path: testInfo.outputPath(theme.startsWith('日光') ? 'chat-light.png' : 'chat-dark.png') });
  }
});

test('迟到的反馈只标记原回答，切换后的新回答保留反馈入口', async ({ page }) => {
  await login(page);
  await send(page, 'P1001 库存是多少？');
  let delayed;
  await page.route('**/feedback', route => { delayed = route; });
  await page.getByRole('button', { name: '有帮助', exact: true }).click();
  await expect.poll(() => Boolean(delayed)).toBeTruthy();
  await newConversation(page);
  await send(page, 'P1002 库存是多少？');
  await delayed.fulfill({ status: 201, json: { feedback_id: 'public-delayed-feedback', status: 'accepted' } });
  await expect(page.locator('.msg__feedback-done')).toHaveCount(0);
  await expect(page.getByRole('button', { name: '有帮助', exact: true })).toBeEnabled();
  await showHistory(page);
  await page.getByRole('button', { name: '打开会话：P1001 库存是多少？', exact: true }).click();
  await expect(page.locator('.msg__feedback-done')).toHaveText('反馈已提交。');
  await expect(page.getByText('反馈已提交。', { exact: true })).toHaveCount(1);
});

test('商品刷新使用已提交关键词，快速操作入口不重复且支持键盘', async ({ page }) => {
  await login(page);
  await go(page, '商品');
  await field(page, '搜索商品').fill('P1002');
  await content(page).getByRole('button', { name: '查询', exact: true }).click();
  await expect(page.locator('.catalogue__table tbody tr')).toHaveCount(1);
  await field(page, '搜索商品').fill('尚未提交的输入');
  const refreshed = page.waitForResponse(r => r.url().endsWith('/products?keyword=P1002'));
  await runCommand(page, '刷新当前视图');
  await refreshed;
  await expect(field(page, '搜索商品')).toHaveValue('尚未提交的输入');
  await expect(page.locator('.catalogue__table tbody tr')).toContainText('P1002');
  // 原顶部按钮入口改为统一快捷键。
  await page.keyboard.press('Control+k');
  const options = page.getByRole('listbox').getByRole('option');
  // 原计数 17；包含新增创作菜单的完整命令目录为 21。
  // 原21项；当前管理员新增账号管理命令，共22项。
  await expect(options).toHaveCount(22);
  const ids = await options.evaluateAll(nodes => nodes.map(node => node.id));
  expect(new Set(ids).size).toBe(ids.length);
  await page.getByRole('combobox', { name: '搜索页面或操作' }).fill('工作流');
  await page.getByRole('combobox', { name: '搜索页面或操作' }).press('Enter');
  await expect(page).toHaveURL(/#studio\/workflows$/);
});

test('资料文件迟到读取不覆盖编辑，切分设置按检索片段计算', async ({ page }) => {
  await page.addInitScript(() => {
    File.prototype.text = function () { return new Promise(resolve => { window.finishSyntheticFile = () => resolve('迟到的公开文件正文'); }); };
  });
  await login(page);
  await go(page, '资料');
  await page.locator('.doc__file input[type=file]').first().setInputFiles({ name: 'public-guide.txt', mimeType: 'text/plain', buffer: Buffer.from('公开资料') });
  await expect(content(page)).toContainText('正在载入文件');
  await expect(content(page).getByRole('button', { name: '发布知识库版本', exact: true })).toBeDisabled();
  await field(page, '资料内容').fill('编辑后的公开正文');
  await page.evaluate(() => window.finishSyntheticFile());
  await expect(field(page, '资料内容')).toHaveValue('编辑后的公开正文');
  await page.locator('.chunking-config summary').click();
  await page.getByRole('spinbutton', { name: '文档衔接', exact: true }).fill('24');
  await field(page, '检索片段大小').fill('160');
  await expect(page.locator('.chunking-config__percent')).toHaveText('15%');
  await page.getByRole('spinbutton', { name: '文档切分大小', exact: true }).fill('1600');
  await expect(page.locator('.chunking-config__percent')).toHaveText('15%');
});

/* 原流程（页面入口改版前，已注释）：
test('导入类型重复点击保留文件，连接系统各自保留草稿和授权编号', async ({ page }) => {
  await login(page);
  await go(page, '导入');
  const profile = page.locator('.import__profile').filter({ hasText: '库存快照' });
  await profile.click();
  await page.locator('.filedrop input[type=file]').setInputFiles({ name: 'public-retained.csv', mimeType: 'text/csv', buffer: Buffer.from('snapshot_at,product_id,available_stock,locked_stock,in_transit_stock\n') });
  await profile.click();
  await expect(page.locator('.filedrop')).toContainText('public-retained.csv');
  await content(page).getByRole('tab', { name: /外部系统/ }).click();
  await content(page).getByLabel('查找系统').fill('');
  const connectors = page.locator('.import__connector');
  await expect.poll(() => connectors.count()).toBeGreaterThan(1);
  await connectors.nth(0).click();
  await field(page, '连接名称').fill('公开来源 A');
  await field(page, '数据资源标识').fill('public_table_a');
  await field(page, '授权登记编号').fill('public-auth-a');
  await connectors.nth(1).click();
  await field(page, '连接名称').fill('公开来源 B');
  await connectors.nth(0).click();
  await expect(field(page, '连接名称')).toHaveValue('公开来源 A');
  await expect(field(page, '数据资源标识')).toHaveValue('public_table_a');
  await expect(field(page, '授权登记编号')).toHaveValue('public-auth-a');
  await content(page).getByRole('button', { name: '使用该来源上传 CSV', exact: true }).click();
  await expect(field(page, '授权登记编号')).toHaveValue('public-auth-a');
});

*/
test('导入类型重复点击保留文件，连接系统各自保留草稿和授权编号',async({page})=>{
 await login(page);const dialog=await openManualUpload(page);const profile=dialog.locator('.import__profile').filter({hasText:'库存快照'});
 await dialog.locator('.filedrop input[type=file]').setInputFiles({name:'public-retained.csv',mimeType:'text/csv',buffer:Buffer.from('snapshot_at,product_id,available_stock,locked_stock,in_transit_stock\n')});await profile.click();await expect(dialog.locator('.filedrop')).toContainText('public-retained.csv');await dialog.getByRole('button',{name:'关闭',exact:true}).click();
 await go(page,'外部数据接入');const providers=page.locator('.external__providers button');await expect.poll(()=>providers.count()).toBeGreaterThan(1);await providers.nth(0).click();await field(page,'连接名称').fill('公开来源 A');await field(page,'数据资源标识').fill('public_table_a');await field(page,'授权登记编号').fill('public-auth-a');await providers.nth(1).click();await field(page,'连接名称').fill('公开来源 B');await providers.nth(0).click();
 await expect(field(page,'连接名称')).toHaveValue('公开来源 A');await expect(field(page,'数据资源标识')).toHaveValue('public_table_a');await expect(field(page,'授权登记编号')).toHaveValue('public-auth-a');await expect(page.locator('.external input[type=file]')).toHaveCount(0);
});

test('个人偏好未改动时禁止保存，刷新不会覆盖未保存的选择', async ({ page }) => {
  await login(page);
  await page.getByRole('button', { name: '打开账号菜单' }).click();
  await page.locator('.topbar__popover').getByRole('button', { name: '个人中心', exact: true }).click();
  await content(page).getByRole('button', { name: '界面偏好', exact: true }).click();
  await expect(content(page).getByRole('button', { name: '保存偏好', exact: true })).toBeDisabled();
  const selected = await page.locator('.profile__theme-option.is-active').innerText();
  const target = selected === '日光 · 暖色' ? '暮色 · 铜与玉' : '日光 · 暖色';
  await content(page).getByRole('button', { name: target, exact: true }).click();
  await expect(content(page).getByRole('button', { name: '保存偏好', exact: true })).toBeEnabled();
  await content(page).getByRole('button', { name: selected, exact: true }).click();
  await expect(content(page).getByRole('button', { name: '保存偏好', exact: true })).toBeDisabled();
  await content(page).getByRole('button', { name: target, exact: true }).click();
  await content(page).getByRole('button', { name: '刷新资料', exact: true }).click();
  await expect(content(page).getByRole('button', { name: target, exact: true })).toHaveAttribute('aria-pressed', 'true');
  await expect(content(page).getByRole('button', { name: '保存偏好', exact: true })).toBeEnabled();
});

test('Studio 按分区读取，慢目录请求不阻塞运行页面', async ({ page }) => {
  await login(page);
  const requests = [];
  let agentsRoute;
  page.on('request', request => { if (/\/api\/v1\/(agents|workflows|agent-runs|releases)/.test(request.url())) requests.push(new URL(request.url()).pathname); });
  await page.route('**/api/v1/agents', route => { agentsRoute = route; });
  await go(page, '智能体');
  await expect.poll(() => Boolean(agentsRoute)).toBeTruthy();
  await go(page, '运行');
  await expect.poll(() => requests.includes('/api/v1/agent-runs')).toBeTruthy();
  await expect(page.getByRole('heading', { name: '运行记录', exact: true })).toBeVisible();
  expect(requests.filter(path => ['/api/v1/releases', '/api/v1/workflows', '/api/v1/agents/eval-baseline'].includes(path))).toEqual([]);
  const agents = await agentsRoute.fetch();
  await agentsRoute.fulfill({ response: agents });
  await page.unroute('**/api/v1/agents');
  await go(page, '智能体');
  await expect(page.locator('.agents__item').first()).toBeVisible();
  await expect(content(page).getByRole('button', { name: '刷新', exact: true })).toHaveCount(1);
});

test('运行详情 A → B → A 拒绝旧响应，并支持失败后重试', async ({ page }) => {
  await login(page);
  const runs = ['public-run-a', 'public-run-b'].map(run_id => ({ run_id, workflow_key: run_id, workflow_version: 'v1', run_state: 'completed', total_elapsed_ms: 1, model_called: false }));
  await page.route('**/api/v1/agent-runs', route => route.fulfill({ json: runs }));
  const held = [];
  await page.route('**/api/v1/agent-runs/*', route => { held.push(route); });
  await go(page, '运行');
  const rowA = page.locator('.run').filter({ hasText: 'public-run-a' });
  const rowB = page.locator('.run').filter({ hasText: 'public-run-b' });
  await rowA.getByRole('button', { name: '查看步骤详情', exact: true }).click();
  await expect.poll(() => held.length).toBe(1);
  await rowB.getByRole('button', { name: '查看步骤详情', exact: true }).click();
  await expect.poll(() => held.length).toBe(2);
  await rowA.getByRole('button', { name: '查看步骤详情', exact: true }).click();
  await expect.poll(() => held.length).toBe(3);
  await held[0].fulfill({ json: { run_id: 'public-run-a', steps: [{ step_key: '迟到的旧步骤', step_state: 'ok' }] } });
  await held[1].fulfill({ status: 503, json: { detail: '迟到的 B 错误' } });
  await held[2].fulfill({ status: 503, json: { detail: '当前 A 步骤读取失败' } });
  await expect(rowA).toContainText('当前 A 步骤读取失败');
  await expect(content(page)).not.toContainText('迟到的');
  await rowA.getByRole('button', { name: '重试', exact: true }).click();
  await expect.poll(() => held.length).toBe(4);
  await held[3].fulfill({ json: { run_id: 'public-run-a', steps: [{ step_key: '恢复后的公开步骤', agent_key: 'synthetic', step_state: 'ok', elapsed_ms: 1 }] } });
  await expect(rowA.locator('.steps')).toContainText('恢复后的公开步骤');
});

test('阅读前文时新回答不强制滚动，可主动查看新回答', async ({ page }) => {
  await login(page);
  const held = await holdChats(page);
  await submitHeldQuestion(page, held, '公开长回答');
  await completeChat(held[0].route, Array.from({ length: 55 }, (_, i) => `第 ${i + 1} 段公开合成说明。`).join('\n\n'));
  await expect(page.locator('.msg__answer')).toHaveCount(1);
  await submitHeldQuestion(page, held, '下一轮公开问题');
  await page.locator('.chat__history').evaluate(node => { node.scrollTop = 0; node.dispatchEvent(new Event('scroll')); });
  await completeChat(held[1].route, '新增的公开回答');
  await expect(page.locator('.msg__answer')).toHaveCount(2);
  expect(await page.locator('.chat__history').evaluate(node => node.scrollTop)).toBeLessThan(30);
  await page.getByRole('button', { name: '查看新回答', exact: true }).click();
  await expect(page.getByRole('button', { name: '查看新回答', exact: true })).toHaveCount(0);
  expect(await page.locator('.chat__history').evaluate(node => node.scrollHeight - node.clientHeight - node.scrollTop)).toBeLessThan(10);
});

test('智能体候选在页面内选择生效时间，校验后创建并更新版本记录', async ({ page }, testInfo) => {
  await login(page);
  await go(page, '智能体');
  const agents = page.locator('.agents__item');
  await agents.nth(testInfo.project.name === 'desktop-1024' ? 1 : 0).click();
  await content(page).getByRole('button', { name: '维护草稿', exact: true }).click();
  const version = `v${Date.now()}`;
  await field(page, '新草稿版本').fill(version);
  await action(page, content(page).getByRole('button', { name: '创建草稿', exact: true }), '/drafts');
  await expect(content(page)).toContainText('草稿已创建');
  const history = page.locator('.agents__history');
  await action(page, history.getByRole('button', { name: '登记稳定基线', exact: true }).first(), '/release-baseline');
  await history.locator('.version').filter({ hasText: version }).getByRole('button', { name: '创建发布候选', exact: true }).click();
  const scheduled = field(page, '计划生效时间');
  await scheduled.fill('2020-01-01T00:00');
  await content(page).getByRole('button', { name: '确认创建候选', exact: true }).click();
  await expect(content(page)).toContainText('选择晚于当前时间的生效时间');
  const localFuture = await page.evaluate(() => {
    const date = new Date(Date.now() + 3600000);
    return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  });
  await scheduled.fill(localFuture);
  const response = await action(page, content(page).getByRole('button', { name: '确认创建候选', exact: true }), '/release-candidates');
  const candidate = await response.json();
  expect(candidate.release_id).toBeTruthy();
  await expect(page.locator('.agents__candidate-form')).toHaveCount(0);
  await go(page, '发布');
  await expect(page.locator('.candidate').filter({ hasText: version })).toContainText('候选草稿');
});
