import {randomUUID} from 'node:crypto';
import {expect} from '@playwright/test';

// 统一当前登录入口；只使用隔离服务公开合成账户。
export async function loginSynthetic(page, view='question') {
  await page.goto('/');
  const form=page.locator('#auth-panel-login');
  await expect(form).toBeVisible();
  await form.getByLabel('用户名',{exact:false}).fill('synthetic.owner');
  await form.getByLabel('密码',{exact:false}).fill('Synthetic-Only-2026!');
  // 只重置独立合成库的测试账号，避免会话上限与历史文件污染其他功能用例。
  const health=await page.request.get('/api/v1/health/ready');
  expect((await health.json()).environment).toBe('test');
  const authenticated=await page.request.post('/api/v1/auth/login',{data:{login_name:'synthetic.owner',password:'Synthetic-Only-2026!'}});
  expect(authenticated.status()).toBe(200);
  const stored=await (await page.request.get('/api/v1/auth/history')).json();
  const id='web-'+randomUUID(),now=new Date().toISOString();
  const csrf=(await page.context().cookies()).find(cookie=>cookie.name==='qa_core_csrf');
  const cleared=await page.request.put('/api/v1/auth/history',{headers:{'X-CSRF-Token':decodeURIComponent(csrf.value)},data:{revision:stored.revision,workspace:{currentSessionId:id,sessions:[{id,title:'新会话',customTitle:'',draft:'',outputFormat:'auto',createdAt:now,updatedAt:now,turns:[]}]}}});
  expect(cleared.status()).toBe(200);
  const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/auth/login')&&r.request().method()==='POST'),form.getByRole('button',{name:'登录工作台',exact:true}).click()]);
  expect(response.status()).toBe(200);
  await expect(page.locator('.shell')).toBeVisible();
  if(view==='question') {
    await page.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:'问答',exact:true}).click();
    await expect(page.locator('.chat__main')).toBeVisible();
    // 历史隔离验收用例使用自己的登录助手，保留原账号历史。
    await expect(page.locator('.msg__answer')).toHaveCount(0);
  }
}
export async function openManualUpload(page, label='库存快照 CSV') {
  await page.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:'商品',exact:true}).click();
  await page.getByRole('button',{name:'手动上传',exact:true}).click();
  await page.getByRole('button',{name:label,exact:true}).click();
  // 原助手仅支持销量/库存面板。
  await expect(page.locator(label==='商品主表 CSV'?'.catalog-import':'.manual-upload')).toBeVisible();
  return page.getByRole('dialog');
}

// 为筛选合同准备已发布的完整库存，避免前一用例的一日快照改变后续断言。
export async function publishBaselineInventory(page) {
 const token=await page.evaluate(()=>document.cookie.split('; ').find(c=>c.startsWith('qa_core_csrf='))?.slice('qa_core_csrf='.length));
 const admitted=await page.request.post('/api/v1/imports',{headers:{'X-CSRF-Token':decodeURIComponent(token)},multipart:{entity_kinds:'INVENTORY_SNAPSHOT',files:{name:'public-baseline.csv',mimeType:'text/csv',buffer:Buffer.from('snapshot_at,product_id,available_stock,locked_stock,in_transit_stock\n2026-01-15T12:00:00+08:00,P1001,28,0,0\n2026-01-15T12:00:00+08:00,P1002,0,0,0\n2026-01-15T12:00:00+08:00,P1003,12,0,0\n')},batch_type:'DAILY_PARTITION_SNAPSHOT',source_system:'manual_inventory_csv',source_export_id:'public-'+randomUUID(),schema_version:'qa-core-inventory-snapshot-v1',authorization_scope_ref:'public-synthetic',business_date_start:'2026-01-15',business_date_end:'2026-01-15',complete_snapshot:'true'}});
 expect(admitted.status()).toBe(202);const task=await admitted.json();await expect.poll(async()=>{const rows=await(await page.request.get('/api/v1/imports/tasks?limit=50')).json();return rows.find(t=>t.task_id===task.task_id)?.state;},{timeout:20000}).toBe('completed');
}
