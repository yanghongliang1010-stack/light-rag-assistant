import {test as base,expect} from '@playwright/test';
const test=base.extend({healthyPage:[async({page,context},use)=>{
  const errors=[],external=[];page.on('pageerror',error=>errors.push(error.message));
  await context.route('**/*',route=>{const url=new URL(route.request().url());if(url.hostname==='127.0.0.1')return route.continue();external.push(url.href);return route.abort();});
  await use(page);expect(errors).toEqual([]);expect(external).toEqual([]);await expect(page.locator('vite-error-overlay')).toHaveCount(0);
},{auto:true}]});
async function login(page){await page.goto('/');await page.locator('#auth-panel-login').getByLabel('用户名',{exact:false}).fill('synthetic.owner');await page.locator('#auth-panel-login').getByLabel('密码',{exact:false}).fill('Synthetic-Only-2026!');await page.getByRole('button',{name:'登录工作台',exact:true}).click();await expect(page.locator('.overview-stat')).toHaveCount(4);await expect(page.locator('.overview-chart canvas')).toHaveCount(8);}
const rows=page=>page.locator('.overview-orders tbody tr');
test('经营总览的搜索、分页和状态筛选',async({page})=>{
 await login(page);await expect(page.locator('.overview-heading .dashboard-source')).toHaveText('演示数据');
 await page.getByRole('searchbox',{name:'搜索演示订单或渠道'}).fill('耳机');await expect(rows(page)).toHaveCount(1);await expect(rows(page).first()).toContainText('耳机');
 await page.getByRole('button',{name:'清除搜索'}).click();await expect(rows(page)).toHaveCount(6);
 await page.getByRole('button',{name:'订单下一页'}).click();await expect(page.locator('.overview-orders__pagination')).toContainText('2 / 3');
 await page.getByRole('button',{name:'订单操作',exact:true}).click();await page.getByRole('button',{name:'搜索与筛选',exact:true}).click();await page.getByLabel('付款状态',{exact:true}).selectOption('unpaid');
 await expect(page.locator('.overview-orders .overview-status')).toHaveText(Array(5).fill('待付款'));
});
test('统计周期和日期范围错误可恢复',async({page})=>{
 await login(page);const settings=page.getByRole('button',{name:'设置',exact:true});await settings.click();
 await page.getByLabel('统计周期',{exact:true}).selectOption('week');await expect(page.locator('.overview-stat__value').nth(1)).toHaveText('¥11.4k');
 await page.getByLabel('订单开始日期').fill('2026-10-12');await page.getByLabel('订单结束日期').fill('2026-10-11');await expect(page.getByText(/开始日期不能晚于结束日期/)).toBeVisible();
 await page.getByLabel('订单开始日期').fill('2026-10-10');await expect(rows(page)).toHaveCount(4);
 await page.keyboard.press('Escape');await expect(page.getByLabel('统计周期',{exact:true})).toHaveCount(0);
});
test('演示订单详情、表单门禁和编辑后更新',async({page})=>{
 await login(page);await rows(page).first().click();await page.getByRole('dialog',{name:'订单详情',exact:true}).getByRole('button',{name:'编辑演示订单',exact:true}).click();
 const editor=page.getByRole('dialog',{name:'编辑演示订单',exact:true});await editor.getByLabel('金额（元）',{exact:true}).fill('0');await editor.getByRole('button',{name:'保存演示订单',exact:true}).click();await expect(editor.locator('.overview-field-error')).toBeVisible();
 await editor.getByLabel('金额（元）',{exact:true}).fill('1234.56');await editor.getByRole('button',{name:'保存演示订单',exact:true}).click();await expect(editor).not.toBeVisible();await expect(rows(page).first()).toContainText('1,234.56');
 await page.getByRole('button',{name:'订单操作',exact:true}).click();await page.keyboard.press('Escape');await expect(page.getByRole('button',{name:'新增演示订单',exact:true})).toHaveCount(0);
});
test('预算更新和模拟AI跟进',async({page})=>{
 await login(page);await page.getByRole('button',{name:'调整预算',exact:true}).click();const dialog=page.getByRole('dialog',{name:'调整月度预算',exact:true});
 await dialog.getByLabel('月度预算（元）',{exact:true}).fill('1');await dialog.getByRole('button',{name:'保存预算',exact:true}).click();await expect(dialog.locator('.overview-field-error')).toBeVisible();
 await dialog.getByLabel('月度预算（元）',{exact:true}).fill('120000');await dialog.getByRole('button',{name:'保存预算',exact:true}).click();await expect(page.getByRole('img',{name:'已使用月度预算占比 70%',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'AI 经营分析',exact:true}).click();await expect(page.getByRole('dialog',{name:'AI 经营分析',exact:true})).toContainText('销售增长');await page.getByRole('button',{name:'查看待付款订单',exact:true}).click();await expect(page.locator('.overview-orders .overview-status')).toHaveText(Array(5).fill('待付款'));
});
test('真实商品接口报错不使用演示结果并能恢复',async({page})=>{
 await login(page);await page.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:'商品',exact:true}).click();await expect(page.locator('.catalogue__table tbody tr').first()).toBeVisible();
 await page.route('**/api/v1/products?keyword=BROKEN',route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'真实接口故障验证'})}));
 await page.getByLabel('搜索商品',{exact:true}).fill('BROKEN');await page.getByRole('button',{name:'查询',exact:true}).click();await expect(page.getByText(/真实接口故障验证/)).toBeVisible();
 await page.unroute('**/api/v1/products?keyword=BROKEN');await page.getByLabel('搜索商品',{exact:true}).fill('P1001');await page.getByRole('button',{name:'查询',exact:true}).click();await expect(page.locator('.catalogue__table tbody tr')).toHaveCount(1);await expect(page.locator('.catalogue__table')).toContainText('P1001');
});
test('窄屏菜单、图表和预算操作保持可见',async({page})=>{
 await page.setViewportSize({width:390,height:844});await login(page);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.getByRole('button',{name:'切换导航'}).click();const nav=page.getByRole('navigation',{name:'主导航'});await expect(nav.getByRole('button',{name:'经营总览',exact:true})).toBeVisible();await nav.getByRole('button',{name:'经营总览',exact:true}).click();await expect(page.locator('.shell')).not.toHaveClass(/shell--mobile-open/);
 await page.getByRole('button',{name:'调整预算',exact:true}).click();await expect(page.getByRole('dialog',{name:'调整月度预算',exact:true})).toBeVisible();await page.keyboard.press('Escape');await expect(page.getByRole('dialog',{name:'调整月度预算',exact:true})).not.toBeVisible();
});
