import {test,expect} from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import {loginSynthetic} from './helpers.mjs';
const out=process.env.QA_C_SCREENSHOTS;
const nav=(page,name)=>page.locator('.workspace-nav').getByRole('button',{name,exact:true}).click();
async function shot(page,name){if(out){fs.mkdirSync(out,{recursive:true});await page.screenshot({path:path.join(out,name+'.png'),animations:'disabled'});}}
async function bounded(page){expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);await expect(page.locator('[data-workspace-view]:visible')).toHaveCount(1);}

test('C商品横向预览、真实关联图片、编辑与跨模块入口保持可操作',async({page},info)=>{
 await loginSynthetic(page,'overview');await nav(page,'商品');
 await expect(page.locator('.catalogue__table tbody tr').first()).toBeVisible();
 // Create a public synthetic fragrance record through the actual form.
 const name=`暖光香氛 · ${info.project.name}`,identifier=`C-UI-${Date.now()}`;
 await page.getByRole('button',{name:'新增商品',exact:true}).click();const form=page.getByRole('dialog',{name:'新增商品',exact:true});
 await expect(form.getByRole('button',{name:'保存商品',exact:true})).toBeDisabled();
 await form.getByLabel('商品编号',{exact:false}).fill(identifier);await form.getByLabel('商品名称',{exact:false}).fill(name);await form.getByLabel('售价（元）',{exact:false}).fill('129.00');await form.getByLabel('类别',{exact:true}).fill('公开合成香氛');
 await form.getByRole('button',{name:'保存商品',exact:true}).click();await expect(form).not.toBeVisible();
 const row=page.locator('.catalogue__table tbody tr').filter({hasText:name});await expect(row).toBeVisible();
 const products=await (await page.request.get('/api/v1/products')).json();const product=products.find(p=>p.name===name);
 const csrf=await page.evaluate(()=>decodeURIComponent(document.cookie.split('; ').find(c=>c.startsWith('qa_core_csrf='))?.split('=')[1]||''));
 const uploaded=await page.request.post('/api/v1/creative/assets',{headers:{'X-CSRF-Token':csrf},multipart:{category:'商品原图',rights:'公开合成UI验收图片',product_id:product.product_key||product.product_id,files:{name:'public-ui-photo.jpg',mimeType:'image/jpeg',buffer:fs.readFileSync(new URL('../public/creative-showcase/fragrance.jpg',import.meta.url))}}});
 if(uploaded.status()===409){
  // Duplicate bytes are intentionally rejected; reuse the same public fixture asset.
  const snapshot=await (await page.request.get('/api/v1/creative/workspace')).json();const asset=snapshot.assets.find(a=>a.name==='public-ui-photo.jpg');expect(asset).toBeTruthy();
  const linked=await page.request.patch(`/api/v1/creative/assets/${asset.id}`,{headers:{'X-CSRF-Token':csrf},data:{product_id:product.product_key||product.product_id}});expect(linked.ok()).toBe(true);
 }else expect(uploaded.ok()).toBe(true);
 await row.locator('.catalogue__identity-button').click();const preview=page.getByRole('region',{name:'商品详情'});
 await expect(preview).toBeVisible();await expect(preview.locator('.product-dossier__cover img')).toBeVisible();
 await expect(page.locator('.workspace-rail__monogram')).toHaveText('优');
 expect(await preview.locator('.product-dossier__cover img').evaluate(e=>getComputedStyle(e).objectFit)).toBe('contain');await expect(preview).toContainText(name);
 await expect(page.getByRole('dialog',{name:'商品详情'})).toHaveCount(0);
 expect((await preview.boundingBox()).y).toBeLessThan((await page.locator('.catalogue__table').boundingBox()).y);
 await preview.locator('summary').click();await expect(preview).toContainText('库存快照时间');await preview.locator('summary').click();
 await shot(page,`catalog-${info.project.name}`);await bounded(page);
 await preview.getByRole('button',{name:'编辑商品',exact:true}).click();const editor=page.getByRole('dialog');await expect(editor).toBeVisible();await page.keyboard.press('Escape');await expect(editor).not.toBeVisible();
 await row.locator('.catalogue__identity-button').click();await page.keyboard.press('Escape');await expect(preview).not.toBeVisible();await expect(row.locator('.catalogue__identity-button')).toBeFocused();
 await row.locator('.catalogue__identity-button').click();await preview.getByRole('button',{name:'查看全部',exact:true}).click();await expect(page.locator('[data-workspace-view="assets"]')).toBeVisible();
 await nav(page,'商品');await page.locator('.product-dossier').getByRole('button',{name:'生成图片／视频',exact:true}).click();await expect(page.locator('[data-workspace-view="creative"]')).toBeVisible();
});

test('C公共布局、全模块导航、浅色偏好、Tooltip与下拉菜单',async({page},info)=>{
 test.setTimeout(90000); // 15个模块与两种主题的综合旅程；单项断言仍使用原10秒门禁。
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await loginSynthetic(page,'overview');
 const keys=['经营总览','问答','商品','创作','素材库','流程编排','智能投放','资料','外部数据接入','任务','智能体','监控','反馈','个人中心','账号管理'];
 for(const name of keys){
  if(await page.locator('.shell').evaluate(e=>e.classList.contains('shell--compact')))await page.getByRole('button',{name:'展开导航',exact:true}).click();
  await nav(page,name);await bounded(page);await expect(page.locator('.workspace-nav [aria-current="page"]')).toHaveAttribute('aria-label',name);
  if(out&&info.project.name==='desktop-1440'&&['经营总览','创作','素材库','资料','个人中心','流程编排'].includes(name)){await page.waitForTimeout(350);await shot(page,name);}
 }
 const theme=page.getByRole('button',{name:'选择界面主题',exact:true});await theme.hover();await expect(page.getByRole('tooltip')).toContainText('选择界面主题');await theme.click();await expect(page.getByRole('tooltip')).toHaveCount(0);
 await page.getByRole('button',{name:'浅色工作台',exact:true}).click();await expect(page.locator('html')).toHaveAttribute('data-theme','light');await nav(page,'商品');await shot(page,`light-${info.project.name}`);
 await theme.click();await page.getByRole('button',{name:'深色工作台',exact:true}).click();await expect(page.locator('html')).toHaveAttribute('data-theme','dark');
 expect(await page.locator('.workbench-root').evaluate(e=>getComputedStyle(e).getPropertyValue('--seal').trim())).toBe('#e7c98a');
 await page.getByRole('button',{name:'打开账号菜单',exact:true}).click();await expect(page.getByRole('button',{name:'退出登录',exact:true})).toBeVisible();await page.keyboard.press('Escape');
 expect(errors).toEqual([]);
});

test('C商品界面桌面与手机不溢出、移动导航与预览关闭',async({page},info)=>{
 test.skip(info.project.name!=='desktop-1440','one responsive sweep');await loginSynthetic(page,'overview');await nav(page,'商品');await expect(page.locator('.catalogue__table tbody tr').first()).toBeVisible();
 for(const [width,height]of [[1920,1080],[1280,800],[390,844]]){
  await page.setViewportSize({width,height});await bounded(page);
  await page.locator('.catalogue__identity-button').first().click();await expect(page.locator('.product-dossier')).toBeVisible();await bounded(page);await shot(page,`catalog-${width}-${height}`);
  await page.getByRole('button',{name:'关闭商品预览',exact:true}).click();
 }
 await page.getByRole('button',{name:'切换导航',exact:true}).click();await expect(page.locator('.workspace-rail')).toBeInViewport();await nav(page,'资料');await expect(page.locator('.knowledge-page')).toBeVisible();await bounded(page);
 await page.getByRole('button',{name:'切换导航',exact:true}).click();await nav(page,'个人中心');await expect(page.locator('.profile-view')).toBeVisible();await bounded(page);
});
