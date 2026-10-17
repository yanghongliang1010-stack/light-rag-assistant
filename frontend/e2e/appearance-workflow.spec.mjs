import {test,expect} from '@playwright/test';
import {loginSynthetic} from './helpers.mjs';
async function appearance(page){await page.getByRole('button',{name:'选择界面主题',exact:true}).click();await page.getByRole('button',{name:'界面外观设置',exact:true}).click();return page.getByRole('dialog',{name:'全局外观',exact:true});}
const navigate=(page,name)=>page.getByRole('navigation',{name:'主导航'}).getByRole('button',{name,exact:true}).click();
test('上传背景应用可见、显式保存并在刷新后恢复，默认外观可恢复',async({page},info)=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await loginSynthetic(page,'overview');let dialog=await appearance(page);
 await dialog.getByRole('tab',{name:'背景',exact:true}).click();
 await dialog.locator('input[type=file]').setInputFiles({name:'公开合成背景.svg',mimeType:'image/svg+xml',buffer:Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="900"><rect width="1440" height="900" fill="#237756"/><circle cx="700" cy="350" r="300" fill="#8eb5a1"/></svg>')});
 await expect(dialog.locator('.appearance__preview img')).toBeVisible();
 await dialog.getByRole('button',{name:'保存设置',exact:true}).click();
 await expect(page.getByRole('status').filter({hasText:'设置已保存'})).toBeVisible();
 await dialog.getByRole('button',{name:'应用设置',exact:true}).click();
 await expect(dialog).not.toBeVisible();
 await expect(page.locator('.global-background img')).toHaveJSProperty('complete',true);
 expect(await page.locator('.global-background img').evaluate(img=>img.naturalWidth)).toBe(1440);
 expect(await page.locator('.shell').evaluate(el=>getComputedStyle(el).backgroundColor)).toBe('rgba(0, 0, 0, 0)');
 expect(await page.locator('.shell__content').evaluate(el=>getComputedStyle(el).getPropertyValue('--app-surface-alpha').trim())).toBe('0.75');
 await page.reload();await expect(page.locator('.global-background img')).toBeVisible();
 await expect.poll(()=>page.locator('.global-background img').evaluate(img=>img.naturalWidth)).toBe(1440);
 await page.screenshot({path:`/private/tmp/qa-background-${info.project.name}.png`});
 dialog=await appearance(page);await dialog.getByRole('button',{name:'恢复默认外观',exact:true}).click();await dialog.getByRole('button',{name:'应用设置',exact:true}).click();
 await expect(page.locator('.global-background img')).toHaveCount(0);expect(errors).toEqual([]);
});
test('中文自定义颜色、全局样式及单模块跑马灯保存应用和继承',async({page})=>{
 await loginSynthetic(page,'overview');const dialog=await appearance(page);
 await dialog.getByRole('tab',{name:'全局样式',exact:true}).click();
 await dialog.getByLabel('主题颜色名称').selectOption({label:'森林绿'});
 await dialog.getByLabel('界面密度',{exact:true}).selectOption('comfortable');
 await dialog.getByRole('tab',{name:'跑马灯',exact:true}).click();
 await dialog.getByLabel('跑马灯颜色名称',{exact:true}).selectOption({label:'晴蓝'});
 await dialog.getByRole('tab',{name:'单模块',exact:true}).click();
 await dialog.getByLabel('选择业务模块',{exact:true}).selectOption('catalog');
 await dialog.getByLabel('此模块使用独立设置',{exact:true}).check();
 await dialog.getByLabel('单模块颜色名称').selectOption({label:'珊瑚红'});
 await dialog.getByLabel('启用此模块跑马灯',{exact:true}).uncheck();
 await dialog.getByRole('button',{name:'保存设置',exact:true}).click();await dialog.getByRole('button',{name:'应用设置',exact:true}).click();
 await navigate(page,'商品');await page.locator('.catalogue__search input').hover();await page.locator('.catalogue__search input').focus();
 await expect(page.locator('.led-outline:visible')).toHaveCount(0);
 expect(await page.locator('.catalogue__search input').evaluate(el=>getComputedStyle(el).height)).toBe('36px');
 await page.reload();let next=await appearance(page);await next.getByRole('tab',{name:'单模块',exact:true}).click();await next.getByLabel('选择业务模块').selectOption('catalog');
 await expect(next.getByLabel('此模块使用独立设置')).toBeChecked();await expect(next.getByLabel('启用此模块跑马灯')).not.toBeChecked();
 await next.getByRole('button',{name:'此模块恢复跟随全局'}).click();await next.getByRole('button',{name:'应用设置',exact:true}).click();
 await navigate(page,'商品');await page.locator('.catalogue__search input').hover();await page.locator('.catalogue__search input').focus();await expect(page.locator('.led-outline[data-led-kind=field]:visible')).toHaveCount(1);
 expect(await page.locator('.led-outline[data-led-kind=field]:visible').evaluate(el=>getComputedStyle(el).getPropertyValue('--led-color').trim())).toBe('#8cbfff');
 next=await appearance(page);await next.getByRole('button',{name:'恢复默认外观'}).click();await next.getByRole('button',{name:'应用设置',exact:true}).click();
});
test('流程按默认和用户分组、大量创建可滚动、删除取消及确认后刷新保持',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await loginSynthetic(page,'overview');await navigate(page,'流程编排');
 const builtin=page.locator('.flow-library__group').filter({hasText:'系统默认流程'}),custom=page.locator('.flow-library__group').filter({hasText:'用户创建流程'});
 await expect(builtin.getByRole('button').first()).toBeVisible();const builtinCount=await builtin.getByRole('button').count(),count=await custom.getByRole('button').count();
 await builtin.getByRole('button').first().click();await expect(page.getByRole('button',{name:'删除工作流',exact:true})).toHaveCount(0);
 for(let i=0;i<8;i++){await page.getByRole('button',{name:'新建工作流',exact:true}).click();await page.getByRole('dialog',{name:'新建工作流',exact:true}).getByRole('button',{name:'创建工作流',exact:true}).click();await expect(custom.getByRole('button')).toHaveCount(count+i+1);}
 expect(await page.locator('.flow-library__scroll').evaluate(el=>el.scrollHeight>el.clientHeight)).toBe(true);
 await page.getByLabel('工作流名称').fill('公开合成待删除流程');await page.getByRole('button',{name:'保存草稿',exact:true}).click();
 await expect(custom).toContainText('公开合成待删除流程');await page.getByRole('button',{name:'删除工作流',exact:true}).click();let dialog=page.getByRole('dialog',{name:'删除工作流',exact:true});
 await dialog.getByRole('button',{name:'取消',exact:true}).click();await expect(custom).toContainText('公开合成待删除流程');
 await page.getByRole('button',{name:'删除工作流',exact:true}).click();await dialog.getByRole('button',{name:'确认删除',exact:true}).click();await expect(dialog).not.toBeVisible();await expect(custom).not.toContainText('公开合成待删除流程');
 await expect(builtin.getByRole('button')).toHaveCount(builtinCount);await page.reload();await navigate(page,'流程编排');await expect(custom).not.toContainText('公开合成待删除流程');expect(errors).toEqual([]);
});
test('窄屏设置与工作流列表无页面横向溢出',async({page},info)=>{
 await loginSynthetic(page,'overview');await page.setViewportSize({width:390,height:844});const dialog=await appearance(page);await dialog.getByRole('tab',{name:'全局样式'}).click();await expect(dialog.getByRole('button',{name:'应用设置',exact:true})).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await page.screenshot({path:`/private/tmp/qa-appearance-mobile-${info.project.name}.png`});await dialog.getByRole('button',{name:'应用设置'}).click();
});

test('删除接口失败保留当前流程和确认框，重试成功才更新列表',async({page})=>{
 await loginSynthetic(page,'overview');await navigate(page,'流程编排');
 await expect(page.locator('.flow-library__group').filter({hasText:'系统默认流程'}).getByRole('button').first()).toBeVisible();
 const custom=page.locator('.flow-library__group').filter({hasText:'用户创建流程'});const before=await custom.getByRole('button').count();
 await page.getByRole('button',{name:'新建工作流',exact:true}).click();await page.getByRole('dialog',{name:'新建工作流',exact:true}).getByRole('button',{name:'创建工作流',exact:true}).click();await expect(custom.getByRole('button')).toHaveCount(before+1);
 const title=page.getByLabel('工作流名称');await title.fill('公开合成删除失败恢复');await page.getByRole('button',{name:'保存草稿',exact:true}).click();await expect(custom).toContainText('公开合成删除失败恢复');
 await page.route('**/workflow-definitions/*',async route=>{if(route.request().method()==='DELETE')await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'公开合成：删除服务暂不可用'})});else await route.continue();});
 await page.getByRole('button',{name:'删除工作流',exact:true}).click();const dialog=page.getByRole('dialog',{name:'删除工作流',exact:true});await dialog.getByRole('button',{name:'确认删除'}).click();await expect(page.locator('.workflow-workspace>.creative-error')).toContainText('删除服务暂不可用');await expect(dialog).toBeVisible();await expect(title).toHaveValue('公开合成删除失败恢复');
 await page.unroute('**/workflow-definitions/*');await dialog.getByRole('button',{name:'确认删除'}).click();await expect(dialog).not.toBeVisible();await expect(custom).not.toContainText('公开合成删除失败恢复');
});

test('手机工作流列表可展开选择、收起后不占用画布空间',async({page})=>{
 await loginSynthetic(page,'overview');await navigate(page,'流程编排');
 await page.setViewportSize({width:390,height:844});const library=page.locator('.flow-library');const toggle=library.locator('.flow-library__toggle');
 await expect(toggle).toBeVisible();await expect(toggle).toHaveAttribute('aria-expanded','false');await expect(library.locator('.flow-library__scroll')).not.toBeVisible();
 await toggle.click();await expect(toggle).toHaveAttribute('aria-expanded','true');await expect(library.locator('.flow-library__scroll')).toBeVisible();await expect(library.getByRole('heading',{name:/系统默认流程/})).toBeVisible();
 await library.locator('.flow-library__group').first().getByRole('button').first().click();await expect(page.locator('.flow-editor')).toBeVisible();
 await toggle.click();await expect(library.locator('.flow-library__scroll')).not.toBeVisible();expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});
