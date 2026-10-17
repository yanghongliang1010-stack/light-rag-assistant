import {test,expect} from '@playwright/test';
import {loginSynthetic} from './helpers.mjs';
import {randomUUID} from 'node:crypto';
const navigate=(page,name)=>page.locator('.workspace-nav').getByRole('button',{name,exact:true}).click();
test('工作流自定义名称创建、改名刷新保存及画布全屏退出',async({page},info)=>{
 await loginSynthetic(page,'overview');await navigate(page,'流程编排');
 await page.getByRole('button',{name:'新建工作流',exact:true}).click();
 const form=page.getByRole('dialog',{name:'新建工作流',exact:true});
 await form.getByLabel('新流程名称').fill('   ');await expect(form.getByRole('button',{name:'创建工作流',exact:true})).toBeDisabled();
 const name='合成自定义-'+randomUUID().slice(0,5);await form.getByLabel('新流程名称').fill(name);await form.getByRole('button',{name:'创建工作流',exact:true}).click();await expect(form).toBeHidden();
 await expect(page.getByLabel('工作流名称',{exact:true})).toHaveValue(name);
 await page.getByRole('button',{name:'修改名称',exact:true}).click();const rename=page.getByRole('dialog',{name:'修改工作流名称',exact:true});await rename.getByLabel('新流程名称').fill(name+'修改');await rename.getByRole('button',{name:'保存名称',exact:true}).click();await expect(rename).toBeHidden();
 await page.getByRole('button',{name:'全屏画布',exact:true}).click();await expect(page.locator('.flow-editor')).toHaveClass(/is-fullscreen/);
 const size=await page.locator('.flow-editor').boundingBox();expect(size.height).toBeGreaterThanOrEqual(page.viewportSize().height-1);
 await page.screenshot({path:`/private/tmp/qa-workflow-fullscreen-${info.project.name}.png`});
 await page.getByRole('button',{name:'退出全屏',exact:true}).click();await expect(page.locator('.flow-editor')).not.toHaveClass(/is-fullscreen/);
 await page.reload();await expect(page.locator('.flow-library').getByRole('button',{name:new RegExp(name+'修改')})).toBeVisible();
});
test('空素材可查看操作演示，真实HTTP失败不提供自动演示替代',async({page},info)=>{
 await loginSynthetic(page,'overview');
 await page.route('**/api/v1/creative/workspace',async route=>{const response=await route.fetch();const body=await response.json();body.assets=[];await route.fulfill({response,json:body});});
 await navigate(page,'素材库');const panel=page.locator('.demo-data-panel').first();await panel.getByRole('button',{name:'查看演示数据',exact:true}).click();await expect(panel).toContainText('演示数据');
 await panel.getByRole('button',{name:'下一页',exact:true}).click();await expect(panel).toContainText('蜡烛暖光短片');
 await panel.getByLabel('搜索演示记录').fill('保温杯');await expect(panel.locator('tbody tr')).toHaveCount(1);await panel.getByRole('button',{name:'详情 / 编辑',exact:true}).click();
 const dialog=page.getByRole('dialog',{name:'演示记录详情',exact:true});await dialog.getByLabel('演示名称').fill('演示主图保温杯');await dialog.getByRole('button',{name:'保存演示修改',exact:true}).click();await expect(panel).toContainText('演示主图保温杯');
 await page.screenshot({path:`/private/tmp/qa-empty-demo-${info.project.name}.png`});
 await page.unroute('**/api/v1/creative/workspace');await page.route('**/api/v1/creative/workspace',route=>route.fulfill({status:503,json:{detail:'合成服务不可用'}}));await page.reload();await expect(page.locator('.creative-error:visible')).toBeVisible();await expect(page.locator('.demo-data-panel')).toHaveCount(0);
});

test('手机演示面板搜索和表格不撑宽页面',async({page},info)=>{
 test.skip(info.project.name!=='desktop-1440','相同手机尺寸只执行一次');
 await loginSynthetic(page,'overview');
 await page.route('**/api/v1/creative/workspace',async route=>{const response=await route.fetch();const body=await response.json();body.assets=[];await route.fulfill({response,json:body});});
 await navigate(page,'素材库');await page.setViewportSize({width:390,height:844});
 const panel=page.locator('.demo-data-panel').first();await panel.getByRole('button',{name:'查看演示数据',exact:true}).click();await panel.getByLabel('搜索演示记录').fill('帆布');await expect(panel.locator('tbody tr')).toHaveCount(1);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);await page.screenshot({path:'/private/tmp/qa-empty-demo-mobile.png'});
});
