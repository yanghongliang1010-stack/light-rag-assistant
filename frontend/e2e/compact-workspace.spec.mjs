import {test,expect} from '@playwright/test';
import {loginSynthetic} from './helpers.mjs';
test.setTimeout(120000);
async function visit(page,name){await page.locator('.workspace-nav').getByRole('button',{name,exact:true}).click();}
async function fits(page){
 await expect.poll(()=>page.locator('.shell__content').evaluate(el=>el.scrollHeight-el.clientHeight)).toBeLessThan(3);
 expect(await page.locator('.workspace-view-panel:visible').evaluate(el=>el.getBoundingClientRect().bottom)).toBeLessThanOrEqual((await page.viewportSize()).height+1);
}
test('紧凑工作区保留导航和操作，流程接入智能体一屏展示',async({page},info)=>{
 await loginSynthetic(page);
 for(const name of ['商品','素材库','智能投放','任务','账号管理','个人中心','监控','反馈','资料']){
  await visit(page,name);await expect(page.locator('.workspace-view-panel:visible')).toHaveCount(1);
  await expect(page.locator('.shell-page-heading')).toHaveCount(0);
 }
 await visit(page,'流程编排');await expect(page.locator('.flow-canvas')).toBeVisible();await fits(page);
 expect(await page.locator('.flow-canvas').evaluate(el=>el.clientHeight)).toBeGreaterThan(200);
 await page.screenshot({path:`/private/tmp/qa-compact-flow-${info.project.name}.png`});
 await visit(page,'外部数据接入');await expect(page.locator('.external__config')).toBeVisible();await fits(page);
 await page.screenshot({path:`/private/tmp/qa-compact-import-${info.project.name}.png`});
 await page.getByRole('button',{name:'创作与投放',exact:true}).click();await expect(page.locator('.external-creative-connection')).toBeVisible();await expect(page.locator('.external__business')).toBeHidden();await fits(page);
 await page.getByRole('button',{name:'业务数据',exact:true}).click();await expect(page.locator('.external__config')).toBeVisible();
 await visit(page,'智能体');await expect(page.locator('.agents__directory')).toBeVisible();await fits(page);
 await page.screenshot({path:`/private/tmp/qa-compact-studio-${info.project.name}.png`});
});
test('手机工作区保留自然滚动及接入切换',async({page},info)=>{
 test.skip(info.project.name!=='desktop-1440','同一手机尺寸只执行一次');
 await page.setViewportSize({width:390,height:844});await loginSynthetic(page,'overview');
 await page.getByRole('button',{name:'切换导航',exact:true}).click();await visit(page,'外部数据接入');
 await expect(page.locator('.external__tabs')).toBeVisible();await page.getByRole('button',{name:'创作与投放',exact:true}).click();await expect(page.locator('.external-creative-connection')).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
 await page.screenshot({path:'/private/tmp/qa-compact-mobile.png'});
});
