import { test, expect } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
const password = 'Synthetic-Only-2026!';
test.beforeEach(({}, info) => { if (!info.title.includes('适应浏览器宽高')) test.skip(process.env.QA_CORE_BROWSER_TEST_REGISTRATION !== 'true', 'requires isolated registration fixture'); });
async function register(page, name) {
  await page.goto('/'); await page.getByRole('tab', { name: '新用户注册', exact: true }).click();
  const panel = page.locator('#auth-panel-register');
  await expect(panel.getByLabel('邮箱', { exact: false })).toHaveCount(0);
  await panel.getByLabel('用户名', { exact: false }).fill(name);
  await panel.getByLabel('设置密码', { exact: false }).fill(password);
  await panel.getByLabel('确认密码', { exact: false }).fill(password);
  await panel.getByRole('checkbox').check();
  await panel.getByRole('button', { name: '创建账号并登录', exact: true }).click();
  await expect(page.locator('.shell')).toBeVisible();
}
async function logout(page) {
  await page.getByRole('button', { name: '打开账号菜单', exact: true }).click();
  await page.getByRole('button', { name: '退出登录', exact: true }).click();
  await expect(page.locator('#auth-panel-login')).toBeVisible();
}
async function login(page, name) {
  await page.goto('/'); const panel = page.locator('#auth-panel-login');
  await panel.getByLabel('用户名', { exact: false }).fill(name);
  await panel.getByLabel('密码', { exact: false }).fill(password);
  await panel.getByRole('button', { name: '登录工作台', exact: true }).click();
  await expect(page.locator('.shell')).toBeVisible();
}

test('无邮箱账号注册、验证门禁、持久登录与普通用户权限', async ({ page }) => {
  const name = 'synthetic.' + randomUUID().slice(0, 8); await page.goto('/');
  await page.getByRole('tab', { name: '新用户注册', exact: true }).click(); const p = page.locator('#auth-panel-register');
  const button = p.getByRole('button', { name: '创建账号并登录', exact: true });
  await expect(button).toBeDisabled(); await expect(p.locator('input[type=email]')).toHaveCount(0);
  await p.getByLabel('用户名', { exact: false }).fill(name); await p.getByLabel('设置密码', { exact: false }).fill(password);
  await p.getByLabel('确认密码', { exact: false }).fill('wrong'); await p.getByRole('checkbox').check(); await expect(button).toBeDisabled();
  await p.getByLabel('确认密码', { exact: false }).fill(password); await expect(button).toBeEnabled();
  const response = page.waitForResponse(r => r.url().endsWith('/auth/accounts') && r.request().method() === 'POST'); await button.click();
  expect((await response).status()).toBe(201); await expect(page.locator('.shell')).toBeVisible();
  const identity = await (await page.request.get('/api/v1/auth/me')).json(); expect(identity.role).toBe('user'); expect(identity.login_name).toBe(name);
  for (const label of ['账号管理', '智能体', '监控']) await expect(page.locator('.workspace-nav').getByRole('button', { name: label, exact: true })).toHaveCount(0);
  expect((await page.request.get('/api/v1/admin/accounts')).status()).toBe(403);
  await page.goto('/#accounts'); await expect(page.locator('.shell')).toBeVisible(); await expect.poll(() => new URL(page.url()).hash).toBe('#overview');
  await logout(page); await login(page, name); expect((await (await page.request.get('/api/v1/auth/me')).json()).user_id).toBe(identity.user_id);
});

test('两个账号的个人问答历史隔离，退出及重新登录后数据库恢复', async ({ page }) => {
  test.setTimeout(120000); // Multiple login round trips on slower local browsers.
  const first = 'synthetic.a' + randomUUID().slice(0, 8), second = 'synthetic.b' + randomUUID().slice(0, 8);
  await register(page, first); await page.locator('.workspace-nav').getByRole('button', { name: '问答', exact: true }).click();
  await page.getByPlaceholder('输入问题', { exact: true }).fill('P1001 的价格是多少？'); await page.getByRole('button', { name: '发送问题', exact: true }).click();
  await expect(page.locator('.msg__answer')).toHaveCount(1); await expect(page.getByRole('button', { name: '发送问题', exact: true })).toBeVisible();
  await expect.poll(async () => { const data = await (await page.request.get('/api/v1/auth/history')).json(); return data.workspace?.sessions?.flatMap(s => s.turns).some(t => t.status === 'complete'); }).toBe(true);
  await logout(page); await register(page, second); await page.locator('.workspace-nav').getByRole('button', { name: '问答', exact: true }).click();
  await expect(page.getByPlaceholder('输入问题', { exact: true })).toBeVisible(); await expect(page.locator('.msg__answer')).toHaveCount(0);
  const other = await (await page.request.get('/api/v1/auth/history')).json(); expect(other.workspace?.sessions?.flatMap(s => s.turns).length || 0).toBe(0);
  await logout(page); await login(page, first); await page.locator('.workspace-nav').getByRole('button', { name: '问答', exact: true }).click();
  await expect(page.locator('.msg__answer')).toHaveCount(1); await expect(page.locator('.chat__history')).toContainText('P1001 的价格是多少？');
});

test('管理员独立账号管理页面可调整普通用户角色', async ({ page }) => {
  test.setTimeout(120000); // Multiple login round trips on slower local browsers.
  const name = 'synthetic.manage' + randomUUID().slice(0, 8); await register(page, name); await logout(page); await login(page, 'synthetic.owner');
  await page.locator('.workspace-nav').getByRole('button', { name: '账号管理', exact: true }).click();
  const row = page.getByRole('row').filter({ hasText: name }); await expect(row).toBeVisible();
  await row.getByLabel(`${name}的角色`, { exact: true }).selectOption('admin'); await row.getByRole('button', { name: '保存', exact: true }).click();
  await expect(page.getByText('账号权限已更新，对方需要重新登录。', { exact: true })).toBeVisible();
  await logout(page); await login(page, name); await expect(page.locator('.workspace-nav').getByRole('button', { name: '账号管理', exact: true })).toBeVisible();
});

test('登录注册适应浏览器宽高，短屏仅在表单内部滚动', async ({ page }) => {
  const errors = []; page.on('pageerror', e => errors.push(e.message)); await page.goto('/');
  const out = process.env.QA_ACCOUNT_SCREENSHOTS; if (out) fs.mkdirSync(out, { recursive: true });
  const checks = [];
  for (const [width, height] of [[1440,900],[1920,1080],[1280,800],[1280,720],[1024,768],[768,1024],[390,844],[390,667],[844,390]]) {
    await page.setViewportSize({ width, height });
    for (const mode of ['已有账号','新用户注册']) {
      await page.getByRole('tab', { name: mode, exact: true }).click();
      const dimensions = await page.evaluate(() => ({ width: innerWidth, height: innerHeight, horizontal: document.documentElement.scrollWidth - innerWidth, vertical: document.documentElement.scrollHeight - innerHeight }));
      expect(dimensions.horizontal).toBeLessThanOrEqual(1); expect(dimensions.vertical).toBeLessThanOrEqual(1); checks.push({ mode, ...dimensions });
      if (out && [1440,390,768].includes(width)) await page.screenshot({ path: `${out}/${mode === '已有账号' ? 'login' : 'register'}-${width}-${height}.png`, fullPage: true, animations: 'disabled' });
    }
  }
  expect(errors).toEqual([]); if (out) fs.writeFileSync(out + '/checks.json', JSON.stringify({ checks, errors }, null, 2));
});
