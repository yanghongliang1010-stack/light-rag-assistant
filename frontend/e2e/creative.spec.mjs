import {test,expect} from '@playwright/test';
import {loginSynthetic} from './helpers.mjs';
const navigate=(page,name)=>page.getByRole('navigation',{name:'主导航'}).getByRole('button',{name,exact:true}).click();

test('创作示例提交、刷新恢复、人工确认与任务入口',async({page})=>{
  // 原入口直接展示表单；新版先验证创作首页，再进入对应制作页。
  await loginSynthetic(page,'overview');await navigate(page,'创作');
  await expect(page.getByRole('heading',{name:'让好商品，拥有好内容。'})).toBeVisible();
  await page.getByRole('tab',{name:'开始创作',exact:true}).click();
  const submit=page.getByRole('button',{name:'查看提示词并生成',exact:true});
  await expect(submit).toBeDisabled();
  await page.getByLabel('我已确认商品事实与参考素材的用途。').check();
  await submit.click();
  await page.getByRole('dialog',{name:'确认本次创作'}).getByRole('button',{name:'提交创作任务'}).click();
  await expect(page.getByRole('dialog',{name:'确认本次创作'})).not.toBeVisible();
  await expect(page.locator('.creative-run-row').first()).toBeVisible();
  await page.reload();await page.getByRole('tab',{name:'创作任务',exact:true}).click();
  await expect(page.locator('.creative-run-row').first()).toContainText('等待确认',{timeout:15000});
  await page.locator('.creative-run-row').first().getByRole('button',{name:/查看任务/}).click();
  const detail=page.getByRole('dialog',{name:'任务详情'});
  await expect(detail.locator('.creative-result-grid img')).toBeVisible();
  await detail.getByRole('button',{name:'确认成品并继续'}).click();
  await expect(detail).toContainText('已完成');
  await detail.getByRole('button',{name:'关闭',exact:true}).last().click();
  await navigate(page,'任务');await expect(page.locator('.creative-run-row').first()).toContainText('已完成');
});

test('流程复制与发布使用类型化图，问答流程仍可访问',async({page})=>{
  await loginSynthetic(page,'overview');await navigate(page,'流程编排');
  await page.locator('.flow-library').getByRole('button',{name:/商品文字营销图/}).click();
  await page.getByRole('button',{name:'复制流程',exact:true}).click();
  await page.getByLabel('工作流名称').fill('公开合成可维护流程');
  await page.locator('.vue-flow__node[data-id="n1"]').click();
  await page.getByLabel('节点名称').fill('我的商品提示词');
  await page.getByRole('button',{name:'校验并发布',exact:true}).click();
  await expect(page.getByRole('button',{name:'使用流程',exact:true})).toBeVisible();
  await navigate(page,'智能体');await page.locator('.studio').getByRole('button',{name:'工作流',exact:true}).click();await expect(page.locator('.workflows')).toBeVisible();
  await expect(page.getByRole('button',{name:'创作与投放流程编排'})).toBeVisible();
});

test('投放缺成本保持未知，预算预演只更新演示计划',async({page})=>{
  await loginSynthetic(page,'overview');await navigate(page,'智能投放');
  await expect(page.locator('.ads-summary')).toContainText('成本待补齐');
  const campaign=page.locator('.creative-table tbody tr').filter({hasText:'随身保温杯'});
  // 后端示例预算在各浏览器间持久保存；先复核当前值。
  const current = await campaign.innerText();
  const next = current.includes('2,000.00') ? '1800' : '2000';
  const formatted = next === '1800' ? '1,800.00' : '2,000.00';
  await campaign.getByRole('button',{name:'预算预演'}).click();
  await page.getByLabel('拟调整日预算（元）').fill(next);
  await page.getByRole('button',{name:'生成预演方案'}).click();
  await page.getByRole('button',{name:'确认演示调整',exact:true}).click();
  await expect(campaign).toContainText(formatted);
  await page.reload();await expect(page.locator('.creative-table tbody tr').filter({hasText:'随身保温杯'})).toContainText(formatted);
});

test('创作场景筛选只应用参数，不冒充商品素材或生成结果', async ({page}) => {
  await loginSynthetic(page,'overview'); await navigate(page,'创作');
  await page.getByRole('button',{name:'商品视频',exact:true}).click();
  await expect(page.locator('.creative-scene')).toHaveCount(1);
  await page.locator('.creative-scene').click();
  await expect(page.getByRole('heading',{name:'图片生成视频',exact:true})).toBeVisible();
  await expect(page.getByLabel('创作类型',{exact:true})).toHaveValue('video');
  await expect(page.getByRole('button',{name:'选择参考图片（0）',exact:true})).toBeVisible();
  await expect(page.locator('.creation-example')).toContainText('风格示例 · 非生成结果');
  await page.getByText('镜头、背景与模板设置',{exact:true}).click();
  await expect(page.getByLabel('场景背景',{exact:true})).toHaveValue('干净的品牌色影棚');
  await page.getByLabel('我已确认商品事实与参考素材的用途。').check();
  await page.getByRole('button',{name:'查看提示词并生成',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('图片生视频需要先选择参考图片');
  await expect(page.getByRole('dialog',{name:'确认本次创作'})).not.toBeVisible();
});

test('编辑器主操作留在视口内，流程导航展开可恢复，总览卡片不重叠',async({page})=>{
  await loginSynthetic(page,'overview');
  // 原来登录后立即测量；总览数据异步读取，需等待实际卡片渲染。
  await expect(page.locator('.overview-top-row')).toBeVisible();
  await expect(page.locator('.overview-middle-row')).toBeVisible();
  const rows = await page.evaluate(()=>{
    const top=document.querySelector('.overview-top-row').getBoundingClientRect();
    const middle=document.querySelector('.overview-middle-row').getBoundingClientRect();
    const children=[...document.querySelectorAll('.overview-top-row>article')].map(e=>e.getBoundingClientRect().bottom);
    return {bottom:Math.max(top.bottom,...children),nextTop:middle.top};
  });
  expect(rows.nextTop).toBeGreaterThanOrEqual(rows.bottom);
  await navigate(page,'创作');await page.getByRole('tab',{name:'开始创作',exact:true}).click();
  const submit=page.getByRole('button',{name:'查看提示词并生成',exact:true});
  const box=await submit.boundingBox();expect(box.y+box.height).toBeLessThanOrEqual(page.viewportSize().height);
  await navigate(page,'流程编排');await expect(page.locator('.shell')).toHaveClass(/shell--compact/);
  await page.getByRole('button',{name:'展开导航',exact:true}).click();
  await expect(page.locator('.shell')).not.toHaveClass(/shell--compact/);
  await expect(page.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:'流程编排',exact:true})).toHaveAttribute('aria-current','page');
  await navigate(page,'素材库');await expect(page.locator('.shell')).not.toHaveClass(/shell--compact/);
});
