import {test,expect} from '@playwright/test';
import {loginSynthetic} from './helpers.mjs';
test.setTimeout(120000);
const navigate=(page,name)=>page.locator('.workspace-nav').getByRole('button',{name,exact:true}).click();
async function enter(page){await page.getByRole('button',{name:'平台展示模式',exact:true}).click();await expect(page.getByRole('button',{name:'演示数据 · 切换真实',exact:true})).toHaveAttribute('aria-pressed','true');}
test('完整平台展示直接填充原页面，真实工作区不被演示覆盖',async({page},info)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await loginSynthetic(page,'overview');const realBefore=await (await page.request.get('/api/v1/products')).json();await enter(page);
 await expect(page.locator('.overview-page-error')).toHaveCount(0);await expect(page.locator('.overview-stat')).toHaveCount(4);
 const entries=[['商品','.catalogue__table tbody tr'],['素材库','.asset-grid article'],['流程编排','.flow-library__group button'],['智能投放','.creative-table tbody tr'],['任务','.task'],['资料','.version'],['外部数据接入','.external__connections article'],['智能体','.agents__item'],['反馈','.feedback__queue-item'],['账号管理','.account-directory tbody tr']];
 for(const [name,selector] of entries){await navigate(page,name);await expect(page.locator(selector).first()).toBeVisible();expect(await page.locator('.workspace-view-panel:visible').count()).toBe(1);await page.screenshot({path:`/private/tmp/qa-platform-${info.project.name}-${name}.png`});}
 await navigate(page,'监控');await expect(page.locator('.dashboard-page')).toContainText('240');await navigate(page,'问答');await expect(page.locator('.msg__answer').first()).toBeVisible();
 const after=await(await page.request.get('/api/v1/products')).json();expect(after.length).toBe(realBefore.length);
 await page.getByRole('button',{name:'演示数据 · 切换真实',exact:true}).click();await navigate(page,'商品');await expect.poll(()=>page.locator('.catalogue__table tbody tr').count()).toBe(Math.min(realBefore.length,10));expect(errors).toEqual([]);
});
test('总览503错误保持可见，明确进入展示模式后图表恢复',async({page})=>{
 await loginSynthetic(page,'overview');await page.route('**/api/v1/overview?**',route=>route.fulfill({status:503,json:{detail:'公开合成总览故障'}}));await page.reload();await expect(page.locator('.overview-page-error')).toContainText('公开合成总览故障');await enter(page);await expect(page.locator('.overview-page-error')).toHaveCount(0);await expect(page.locator('.overview-stat')).toHaveCount(4);
});
test('手机展示模式菜单和内容不撑宽页面',async({page},info)=>{
 test.skip(info.project.name!=='desktop-1440','重复手机尺寸');await loginSynthetic(page,'overview');await enter(page);await navigate(page,'商品');await page.setViewportSize({width:390,height:844});expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);await expect(page.getByRole('button',{name:'演示数据 · 切换真实',exact:true})).toBeVisible();await page.screenshot({path:'/private/tmp/qa-platform-mobile.png'});
});

test('展示商品新增到目录并完成创作确认，真实数据库不接收写入',async({page})=>{
 await loginSynthetic(page,'overview');const before=await(await page.request.get('/api/v1/products')).json();await enter(page);
 const mutations=[];page.on('request',request=>{if(request.method()!=='GET'&&/\/api\/v1\/(products|creative)/.test(request.url()))mutations.push(request.url());});
 await navigate(page,'商品');await page.getByRole('button',{name:'新增商品',exact:true}).click();const editor=page.getByRole('dialog',{name:'新增商品',exact:true});
 await editor.getByLabel('商品编号',{exact:false}).fill('展示新品-'+Date.now());await editor.getByLabel('商品名称',{exact:false}).fill('展示新品保温杯');await editor.getByLabel('类别',{exact:false}).fill('杯具');await editor.getByLabel('售价（元）',{exact:false}).fill('139');await editor.getByText('来源与补充资料',{exact:true}).click();await editor.getByLabel('描述',{exact:false}).fill('500ml雾蓝色旋盖保温杯，带便携提环。');await editor.getByRole('button',{name:'保存商品',exact:true}).click();await expect(editor).toBeHidden();await expect(page.locator('.catalogue__table')).toContainText('展示新品保温杯');
 await page.getByRole('button',{name:'查看 展示新品保温杯',exact:true}).click();await page.getByRole('button',{name:'生成图片／视频',exact:true}).click();if(!await page.getByLabel('我已确认商品事实与参考素材的用途。').isVisible())await page.getByRole('tab',{name:'开始创作',exact:true}).click();await page.getByLabel('我已确认商品事实与参考素材的用途。').check();await page.getByRole('button',{name:'查看提示词并生成',exact:true}).click();await page.getByRole('dialog',{name:'确认本次创作'}).getByRole('button',{name:'提交创作任务',exact:true}).click();
 const detail=page.getByRole('dialog',{name:'任务详情',exact:true});await expect(detail).toBeVisible();await expect(detail).toContainText('展示新品保温杯');await detail.getByRole('button',{name:'确认成品并继续',exact:true}).click();await expect(detail).toContainText('已完成',{timeout:20000});
 const after=await(await page.request.get('/api/v1/products')).json();expect(after.length).toBe(before.length);expect(mutations).toEqual([]);
});
