import {test,expect} from '@playwright/test';

test('登录视觉升级保持校验、密码显隐及原表单状态',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('/');const login=page.locator('#auth-panel-login');await expect(login).toBeVisible();
 await expect(page.locator('.auth-hero-copy h1')).toHaveText('让业务流程清晰的向前');
 await expect(page.locator('.auth-hero-copy .auth-aside__description')).toHaveCount(0);
 await login.getByRole('button',{name:'登录工作台',exact:true}).click();
 await expect(login.locator('input[aria-invalid=true]')).toHaveCount(2);
 const password=login.getByLabel('密码',{exact:false});await password.fill('Synthetic-Only-2026!');
 const toggle=login.getByRole('button',{name:'显示输入内容',exact:true});await toggle.click();await expect(password).toHaveAttribute('type','text');await expect(password).toHaveValue('Synthetic-Only-2026!');
 await login.getByRole('button',{name:'隐藏输入内容',exact:true}).click();await expect(password).toHaveAttribute('type','password');
 await page.getByRole('tab',{name:'新用户注册',exact:true}).click();await expect(page.locator('#auth-panel-register')).toBeVisible();await expect(login).not.toBeVisible();
 await page.getByRole('tab',{name:'已有账号',exact:true}).click();await expect(password).toHaveValue('Synthetic-Only-2026!');
 await expect(page.locator('.auth-tabs__indicator')).not.toHaveClass(/is-register/);expect(errors).toEqual([]);
});

test('登录手机布局及减少动态效果保留全部操作',async({page})=>{
 await page.setViewportSize({width:390,height:844});await page.emulateMedia({reducedMotion:'reduce'});await page.goto('/');await expect(page.locator('#auth-panel-login')).toBeVisible();
 await expect.poll(()=>page.evaluate(()=>document.querySelector('.auth-entry').getAnimations({subtree:true}).filter(a=>a.playState==='running').length)).toBe(0);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 const input=page.locator('#auth-panel-login input').first();expect((await input.boundingBox()).height).toBe(50);
 await page.getByRole('tab',{name:'新用户注册',exact:true}).click();await expect(page.getByRole('button',{name:'创建账号并登录',exact:true})).toBeDisabled();
 await expect(page.locator('#auth-panel-register input[type=email]')).toHaveCount(0);
 await expect(page.getByRole('button',{name:'创建账号并登录',exact:true})).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});
