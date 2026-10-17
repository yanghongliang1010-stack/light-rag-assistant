import test from "node:test";
import assert from "node:assert/strict";
import { reactive } from "vue";
import {
  compilePrompt,
  validateWorkflow,
  validateRunInput,
  adMetrics,
  diagnoseAds,
  cents,
  copy,
} from "../src/services/creative/contract.js";
import { createApiCreativeService } from "../src/services/creative/api-service.js";
const graph = () => ({
  name: "公开合成图",
  nodes: ["input", "prompt", "image", "review", "save"].map((kind, i) => ({
    id: `n${i}`,
    data: { kind, label: kind },
    position: { x: i * 200, y: 0 },
  })),
  edges: [0, 1, 2, 3].map((i) => ({
    id: `e${i}`,
    source: `n${i}`,
    target: `n${i + 1}`,
  })),
});
const row = {
  spend_cents: 1000,
  revenue_cents: 5000,
  refund_cents: 100,
  cost_cents: 2000,
  fees_cents: 500,
  impressions: 1000,
  clicks: 50,
  orders: 5,
};
test("模板填充只使用显式变量", () =>
  assert.equal(
    compilePrompt(
      { body: "{{product}}：{{facts}}" },
      { product_name: "公开合成杯", facts: "蓝色" },
    ),
    "公开合成杯：蓝色",
  ));
test("缺少必填变量不允许空字符串替代", () =>
  assert.throws(
    () =>
      compilePrompt({ body: "{{product}} {{facts}}" }, { product_name: "杯" }),
    /商品事实/,
  ));
test("Vue 表单快照可脱离 Proxy", () => {
  const input = reactive({ nested: { name: "示例" }, items: [{ value: 1 }] });
  const snapshot = copy(input);
  input.nested.name = "新";
  assert.equal(snapshot.nested.name, "示例");
  assert.equal(snapshot.items[0].value, 1);
});
test("默认图具有确认和保存路径", () =>
  assert.deepEqual(validateWorkflow(graph()), []));
test("循环依赖不可发布", () => {
  const g = graph();
  g.edges.push({ source: "n2", target: "n1" });
  assert.match(validateWorkflow(g).join(" "), /循环/);
});
test("跨类型连线不可发布", () => {
  const g = graph();
  g.edges.push({ source: "n2", target: "n1" });
  assert.match(validateWorkflow(g).join(" "), /不能连接/);
});
test("无效节点结构返回中文问题", () =>
  assert.deepEqual(validateWorkflow({ nodes: [{ id: "a" }], edges: [] }), [
    "节点或连线格式错误。",
  ]));
test("所有保存路径必须经过人工确认", () => {
  const g = graph();
  g.edges.push({ source: "n2", target: "n4" });
  assert.match(validateWorkflow(g).join(" "), /所有分支/);
});
test("生成前的确认不能代替成品确认", () => {
  const g = graph();
  g.nodes[2].data.kind = "review";
  g.nodes[3].data.kind = "image";
  assert.match(validateWorkflow(g).join(" "), /生成／分析后/);
});
test("条件节点需要两个可见分支", () => {
  const g = graph();
  g.nodes[1].data.kind = "condition";
  assert.match(validateWorkflow(g).join(" "), /两个|都需要/);
});
test("图片生视频需要图片且商品事实已确认", () => {
  const input = {
    product_name: "公开合成杯",
    facts: "蓝色",
    mode: "video",
    ratio: "9:16",
    duration: 8,
    budget: 0,
    confirmed_facts: true,
    asset_ids: [],
  };
  assert.throws(
    () => validateRunInput(input, { domain: "creative" }),
    /参考素材/,
  );
  assert.throws(
    () =>
      validateRunInput(
        { ...input, confirmed_facts: false },
        { domain: "creative" },
      ),
    /确认/,
  );
});
test("实拍拼接至少两张图片", () =>
  assert.throws(
    () =>
      validateRunInput(
        {
          product_name: "公开商品",
          facts: "实拍",
          mode: "slideshow",
          ratio: "9:16",
          duration: 8,
          budget: 0,
          confirmed_facts: true,
          asset_ids: ["one"],
        },
        { domain: "creative" },
      ),
    /至少/,
  ));
test("金额分转换避免浮点乘法误差", () => {
  assert.equal(cents("0.29"), 29);
  assert.equal(cents("123.01"), 12301);
  assert.throws(() => cents("1.001"), /小数/);
});
test("贡献收益明确扣除成本且ROAS不是利润", () => {
  const m = adMetrics([row]);
  assert.equal(m.contribution_cents, 1400);
  assert.equal(m.roas, 5);
  assert.equal(m.cpa_cents, 200);
  assert.equal(m.ctr, 0.05);
  assert.equal(m.cvr, 0.1);
});
test("缺成本保留未知收益，不填零", () => {
  const m = adMetrics([{ ...row, cost_cents: null }]);
  assert.equal(m.contribution_cents, null);
  assert.equal(m.cost_missing, true);
  assert.match(
    diagnoseAds([{ ...row, cost_cents: null }]).recommendation,
    /补齐/,
  );
});
test("没有数据或零分母不显示伪造回报", () => {
  assert.equal(adMetrics([]).contribution_cents, null);
  assert.equal(adMetrics([{ ...row, spend_cents: 0, orders: 0 }]).roas, null);
  assert.equal(adMetrics([{ ...row, orders: 0 }]).cpa_cents, null);
});
test("非整数金额和不安全合计明确报错", () => {
  assert.throws(() => adMetrics([{ ...row, spend_cents: 0.1 }]), /异常/);
  assert.throws(
    () => adMetrics([{ ...row, spend_cents: Number.MAX_SAFE_INTEGER }, row]),
    /异常/,
  );
});
test("HTTP错误保持原错误且不切换模拟", async () => {
  const expected = new Error("真实服务错误");
  let calls = 0;
  const service = createApiCreativeService({
    transport: async () => {
      calls++;
      throw expected;
    },
  });
  await assert.rejects(service.snapshot(), (e) => e === expected);
  assert.equal(calls, 1);
  assert.equal(service.source, "api");
});
test("HTTP运行接口沿用工作流和输入结构", async () => {
  const calls = [];
  const service = createApiCreativeService({
    transport: async (path, options) => {
      calls.push({ path, options });
      return { id: "run" };
    },
  });
  await service.startRun("flow-a", { mode: "image" });
  assert.deepEqual(calls, [
    {
      path: "/api/v1/creative/workflow-runs",
      options: {
        method: "POST",
        body: { workflow_id: "flow-a", input: { mode: "image" } },
      },
    },
  ]);
});

test("流程类型和必要输出节点保持一致", () => {
  const image = { ...graph(), domain: "creative", mode: "video" };
  assert.match(validateWorkflow(image).join(" "), /对应的生成／合成节点/);
  const ads = { ...graph(), domain: "ads", mode: "ads" };
  assert.match(validateWorkflow(ads).join(" "), /分析节点/);
});
