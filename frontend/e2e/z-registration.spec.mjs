/* 旧邮箱前端注册流程，按当前要求隐藏，保留对照。
import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';

test('注册全部字段、验证码及同意门禁，创建后能重新登录',async({page})=>{
 test.skip(process.env.QA_CORE_BROWSER_TEST_REGISTRATION!=='true','requires isolated synthetic mailbox; real SMTP is not called');
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await page.goto('/');await page.getByRole('tab',{name:'新用户注册',exact:true}).click();
 const panel=page.locator('#auth-panel-register');const next=panel.getByRole('button',{name:'下一步：邮箱验证',exact:true});await next.click();await expect(panel.getByLabel('邮箱',{exact:false})).toBeVisible();await expect(panel.getByLabel('邮箱验证码',{exact:false})).toHaveCount(0);
 const id=randomUUID().slice(0,8),name='synthetic.'+id,email=name+'@example.invalid';
 await panel.getByLabel('用户名',{exact:false}).fill(name);await panel.getByLabel('邮箱',{exact:false}).fill('invalid');await panel.getByLabel('设置密码',{exact:false}).fill('short');await panel.getByLabel('确认密码',{exact:false}).fill('different');await next.click();await expect(panel.getByLabel('邮箱验证码',{exact:false})).toHaveCount(0);
 await panel.getByLabel('邮箱',{exact:false}).fill(email);await panel.getByLabel('设置密码',{exact:false}).fill('Synthetic-Only-2026!');await panel.getByLabel('确认密码',{exact:false}).fill('Synthetic-Only-2026!');await next.click();await expect(panel.getByLabel('邮箱验证码',{exact:false})).toBeVisible();
 const submit=panel.getByRole('button',{name:'同意并创建账号',exact:true});await expect(submit).toBeDisabled();
 const [sent]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/registration/code')),panel.getByRole('button',{name:'发送验证码',exact:true}).click()]);expect(sent.status()).toBe(200);
 const code=await (await page.request.get('/__synthetic_registration_code?email='+encodeURIComponent(email))).json();await panel.getByLabel('邮箱验证码',{exact:false}).fill(code.code);await expect(submit).toBeDisabled();await panel.getByRole('checkbox').check();await expect(submit).toBeEnabled();
 const [registered]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/auth/registration')&&r.request().method()==='POST'),submit.click()]);expect(registered.status()).toBe(200);await expect(page.locator('.shell')).toBeVisible();await page.getByRole('button',{name:'打开账号菜单',exact:true}).click();await page.getByRole('button',{name:'退出登录',exact:true}).click();
 const login=page.locator('#auth-panel-login');await login.getByLabel('用户名',{exact:false}).fill(name);await login.getByLabel('密码',{exact:false}).fill('Synthetic-Only-2026!');await login.getByRole('button',{name:'登录工作台',exact:true}).click();await expect(page.locator('.shell')).toBeVisible();expect(errors).toEqual([]);
});

*/
import { test, expect } from '@playwright/test';
import { randomUUID } from 'node:crypto';
test('隐藏邮箱前端，保留邮箱注册API兼容且默认普通用户', async ({ page }) => {
  test.skip(process.env.QA_CORE_BROWSER_TEST_REGISTRATION !== 'true', 'only isolated synthetic mailbox');
  await page.goto('/'); await page.getByRole('tab', { name:'新用户注册', exact:true }).click();
  await expect(page.locator('#auth-panel-register input[type=email]')).toHaveCount(0);
  const config = await (await page.request.get('/api/v1/auth/registration/status')).json();
  const csrf = (await page.context().cookies()).find(c => c.name === 'qa_core_csrf').value;
  const headers = { 'X-CSRF-Token': csrf }, name = 'synthetic.legacy' + randomUUID().slice(0,8), email = name + '@example.invalid';
  const sent = await page.request.post('/api/v1/auth/registration/code', { headers, data:{email} }); expect(sent.status()).toBe(200);
  const code = await (await page.request.get('/__synthetic_registration_code?email=' + encodeURIComponent(email))).json();
  const registered = await page.request.post('/api/v1/auth/registration', { headers, data:{ login_name:name, email, password:'Synthetic-Only-2026!', password_confirmation:'Synthetic-Only-2026!', code:code.code, terms_accepted:true, terms_version:config.terms_version } });
  expect(registered.status()).toBe(200); expect((await registered.json()).role).toBe('user');
});
