import {test,expect} from '@playwright/test';
import {loginSynthetic,openManualUpload} from './helpers.mjs';

test('商品配置慢返回时先选文件仍能校验',async({page})=>{
 await loginSynthetic(page);await page.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:'商品',exact:true}).click();await expect(page.getByRole('button',{name:'手动上传',exact:true})).toBeEnabled();
 const held=[];await page.route('**/api/v1/catalog/config',route=>held.push(route));
 const dialog=await openManualUpload(page,'商品主表 CSV');await expect.poll(()=>held.length).toBe(1);
 await dialog.locator('input[type=file]').setInputFiles({name:'public-race.csv',mimeType:'text/csv',buffer:Buffer.from('商品编号,商品名称,售价\nRACE-PUBLIC,公开合成配置竞态,5.99\n')});const inspect=dialog.getByRole('button',{name:'校验并预览',exact:true});await expect(inspect).toBeDisabled();await held[0].continue();await expect(inspect).toBeEnabled();await inspect.click();await expect(dialog.getByRole('button',{name:'确认导入',exact:true})).toBeEnabled();await expect(dialog).toContainText('公开合成配置竞态');
});
