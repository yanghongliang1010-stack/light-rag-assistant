import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';
// Covers repeated round trips across eight modules; allow slow local renders.
test.setTimeout(120000);
const entries=[['catalog','商品','.catalogue'],['import','外部数据接入','.external'],['knowledge','资料','.knowledge-page'],['tasks','任务','.view-root'],['studio','智能体','.studio'],['dashboard','监控','.dashboard-page'],['feedback','反馈','.feedback'],['profile','个人中心','.profile-view']];
async function visit(page,view,label,marker){
 await page.locator('.workspace-nav').getByRole('button',{name:label,exact:true}).click();
 const panel=page.locator(`[data-workspace-view="${view}"]`);
 await expect(panel).toBeVisible(); await expect(panel.locator(marker)).toBeVisible();
 await expect(page.locator('[data-workspace-view]:visible')).toHaveCount(1);
 await expect(page.locator('.chat:visible')).toHaveCount(0);
 await expect(page.locator('.workspace-nav [aria-current=page]')).toHaveAttribute('aria-label',label);
}
async function chat(page){await page.locator('.workspace-nav').getByRole('button',{name:'问答',exact:true}).click();await expect(page.locator('.chat')).toBeVisible();await expect(page.locator('[data-workspace-view]:visible')).toHaveCount(1);}

test('管理员先打开问答，再逐个切换所有业务和管理模块，问答必须隐藏',async({page})=>{
 const warnings=[];page.on('console',m=>{if(m.type()==='warning')warnings.push(m.text());});
 await page.goto('/');const login=page.locator('#auth-panel-login');await login.getByLabel('用户名',{exact:false}).fill('synthetic.owner');await login.getByLabel('密码',{exact:false}).fill('Synthetic-Only-2026!');await login.getByRole('button',{name:'登录工作台',exact:true}).click();await expect(page.locator('.shell')).toBeVisible();
 await chat(page);
 for(const entry of entries){await visit(page,...entry);await chat(page);}
 for(const entry of [...entries].reverse()){await visit(page,...entry);}
 expect(warnings.filter(w=>/non-element root|Runtime directive used on component/.test(w))).toEqual([]);
});

test('新注册普通用户可进入资料与接入，逐个切换业务模块不叠加问答',async({page})=>{
 test.skip(process.env.QA_CORE_BROWSER_TEST_REGISTRATION!=='true','isolated registration');
 await page.goto('/');await page.getByRole('tab',{name:'新用户注册',exact:true}).click();const panel=page.locator('#auth-panel-register');const name='synthetic.nav'+randomUUID().slice(0,8);
 await panel.getByLabel('用户名',{exact:false}).fill(name);await panel.getByLabel('设置密码',{exact:false}).fill('Synthetic-Only-2026!');await panel.getByLabel('确认密码',{exact:false}).fill('Synthetic-Only-2026!');await panel.getByRole('checkbox').check();await panel.getByRole('button',{name:'创建账号并登录',exact:true}).click();await expect(page.locator('.shell')).toBeVisible();
 await chat(page);
 for(const entry of entries.filter(e=>!['studio','dashboard'].includes(e[0]))){await visit(page,...entry);await chat(page);}
 expect((await page.request.get('/api/v1/external/connections')).status()).toBe(200);expect((await page.request.get('/api/v1/knowledge-bases')).status()).toBe(200);expect((await page.request.get('/api/v1/admin/accounts')).status()).toBe(403);
});
