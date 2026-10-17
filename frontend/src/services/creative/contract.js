/** 创作领域的共享合同：图校验、模板变量和确定性演示指标；不调用模型。 */
export const CONTRACT_VERSION = "creative-v1";
export const MODES = [
  { value: "image", label: "文字生成图片" },
  { value: "video", label: "图片生成视频" },
  { value: "promo", label: "宣传短片" },
  { value: "slideshow", label: "实拍图片拼接" },
];
export const NODE_TYPES = {
  input: {
    label: "商品与素材",
    icon: "catalog",
    output: "text",
    inputs: [],
    hint: "读取本次选定的商品事实和素材，不补充缺失卖点。",
  },
  prompt: {
    label: "提示词模板",
    icon: "book",
    output: "text",
    inputs: ["text"],
    hint: "填入模板变量，保留商品事实。模板版本随运行固定。",
  },
  image: {
    label: "生成图片",
    icon: "spark",
    output: "image",
    inputs: ["text"],
    hint: "演示模式生成示意图；真实模式需要已配置的图片模型。",
  },
  video: {
    label: "生成视频",
    icon: "play",
    output: "video",
    inputs: ["image", "text"],
    hint: "演示模式返回本机示例短片，不能视为实际商品外观还原。",
  },
  compose: {
    label: "剪辑合成",
    icon: "apps",
    output: "video",
    inputs: ["image", "video", "text"],
    hint: "将已确认的镜头、字幕和声音组合成片。",
  },
  // analyze:{label:'投放诊断',icon:'gauge',output:'report',inputs:['text'],hint:'并行分析演示报表，指标使用金额分和整数计算。'},
  analyze: {
    label: "投放诊断",
    icon: "gauge",
    output: "report",
    inputs: ["text", "report"],
    hint: "并行分析演示报表，指标使用金额分和整数计算。",
  },
  review: {
    label: "人工确认",
    icon: "check",
    output: "any",
    inputs: ["any"],
    hint: "运行停在这里。查看结果后继续，避免自动使用未经确认的成品。",
  },
  condition: {
    label: "条件分支",
    icon: "workflow",
    output: "any",
    inputs: ["any"],
    hint: "按本次任务类型选择满足或不满足分支；两个分支都需要连线。",
  },
  save: {
    label: "保存结果",
    icon: "import",
    output: "any",
    inputs: ["any"],
    hint: "将已确认的成品保存到素材库。投放仅保存诊断报告，不操作广告账户。",
  },
};
export const RUN_LABELS = {
  queued: "排队中",
  running: "处理中",
  waiting_confirmation: "等待确认",
  completed: "已完成",
  failed: "失败",
  cancelled: "已取消",
};
export const STEP_LABELS = {
  pending: "待执行",
  running: "处理中",
  completed: "已完成",
  skipped: "已跳过",
  waiting_confirmation: "等待确认",
  failed: "失败",
  cancelled: "已取消",
};
export const ACTIVE_RUN_STATES = ["queued", "running"];
export const ASSET_TYPES = { image: "图片", video: "视频", audio: "音频" };
export const FORMAT_OPTIONS = ["1:1", "9:16", "16:9"];
// 原克隆不支持 Vue 响应式 Proxy。
// export function copy(value){return structuredClone(value);}
export function copy(value) {
  if (value == null || typeof value !== "object") return value;
  if (value instanceof Blob) return value;
  if (value instanceof Date) return new Date(value);
  if (Array.isArray(value)) return value.map(copy);
  return Object.fromEntries(
    Object.entries(value).map(([key, item]) => [key, copy(item)]),
  );
}
export function identifier(prefix = "item") {
  return `${prefix}-${crypto.randomUUID()}`;
}
export function requireText(value, label, max = 120) {
  if (typeof value !== "string" || !value.trim() || value.trim().length > max)
    throw new Error(`${label}需要填写 1–${max} 个字符。`);
  return value.trim();
}
export function compilePrompt(template, input) {
  const variables = {
    product: input.product_name,
    facts: input.facts,
    style: input.style,
    background: input.background,
    motion: input.motion,
    duration: input.duration,
    ratio: input.ratio,
    ...input.variables,
  };
  const required = [
    ...new Set(
      [...String(template.body).matchAll(/\{\{\s*([a-z_]+)\s*\}\}/g)].map(
        (x) => x[1],
      ),
    ),
  ];
  const missing = required.filter(
    (key) => variables[key] == null || String(variables[key]).trim() === "",
  );
  if (missing.length)
    throw new Error(
      `模板变量未填写：${missing.map((key) => ({ product: "商品名称", facts: "商品事实", style: "风格", background: "背景", motion: "镜头运动", duration: "时长", ratio: "比例" })[key] || key).join("、")}。`,
    );
  return template.body.replace(/\{\{\s*([a-z_]+)\s*\}\}/g, (_, key) =>
    String(variables[key]),
  );
}
export function validateWorkflow(workflow) {
  const issues = [];
  const nodes = workflow.nodes || [],
    edges = workflow.edges || [];
  if (
    !Array.isArray(nodes) ||
    !Array.isArray(edges) ||
    nodes.some((n) => !n || !n.data || typeof n.id !== "string") ||
    edges.some(
      (e) => !e || typeof e.source !== "string" || typeof e.target !== "string",
    )
  )
    return ["节点或连线格式错误。"];
  if (edges.length > 80) issues.push("最多支持 80 条连线。");
  if (!workflow.name?.trim()) issues.push("请填写工作流名称。");
  if (nodes.length < 2 || nodes.length > 24)
    issues.push("工作流需要 2–24 个节点。");
  const map = new Map(nodes.map((n) => [n.id, n]));
  if (map.size !== nodes.length) issues.push("节点编号重复。");
  if (nodes.filter((n) => n.data?.kind === "input").length !== 1)
    issues.push("需要且只能有一个商品与素材输入节点。");
  if (!nodes.some((n) => n.data?.kind === "save"))
    issues.push("请增加保存结果节点。");
  if (!nodes.some((n) => n.data?.kind === "review"))
    issues.push("发布前需要人工确认节点。");
  const kinds = nodes.map((n) => n.data?.kind);
  if (workflow.domain === "creative") {
    const required = {
      image: ["image"],
      video: ["video"],
      promo: ["video", "compose"],
      slideshow: ["compose"],
    }[workflow.mode];
    if (!required || !required.some((kind) => kinds.includes(kind)))
      issues.push("流程缺少与所选创作类型对应的生成／合成节点。");
  }
  if (workflow.domain === "ads" && !kinds.includes("analyze"))
    issues.push("投放诊断流程需要分析节点。");
  const pairs = new Set();
  for (const n of nodes) {
    if (!NODE_TYPES[n.data?.kind]) issues.push("存在未注册的节点类型。");
    if (!n.data?.label?.trim()) issues.push("节点名称不能为空。");
  }
  for (const edge of edges) {
    const source = map.get(edge.source),
      target = map.get(edge.target);
    if (!source || !target) {
      issues.push("有连线指向不存在的节点。");
      continue;
    }
    const key = `${edge.source}:${edge.sourceHandle || "output"}:${edge.target}`;
    if (pairs.has(key)) issues.push("同一分支存在重复连线。");
    pairs.add(key);
    const out = NODE_TYPES[source.data.kind]?.output,
      inputs = NODE_TYPES[target.data.kind]?.inputs || [];
    if (!inputs.includes("any") && out !== "any" && !inputs.includes(out))
      issues.push(
        `“${source.data.label}”的输出不能连接“${target.data.label}”。`,
      );
    if (target.data.kind === "input") issues.push("输入节点不能有前置依赖。");
  }
  const incoming = (id) => edges.filter((e) => e.target === id),
    outgoing = (id) => edges.filter((e) => e.source === id);
  for (const n of nodes) {
    if (n.data.kind !== "input" && !incoming(n.id).length)
      issues.push(`“${n.data.label}”未接入流程。`);
    if (n.data.kind !== "save" && !outgoing(n.id).length)
      issues.push(`“${n.data.label}”没有后续节点。`);
    if (n.data.kind === "save" && outgoing(n.id).length)
      issues.push("保存结果需要是最后节点。");
    if (
      n.data.kind === "condition" &&
      (!outgoing(n.id).some((e) => e.sourceHandle === "yes") ||
        !outgoing(n.id).some((e) => e.sourceHandle === "no"))
    )
      issues.push("条件节点的满足和不满足分支都需要连线。");
  }
  const done = new Set(),
    remaining = new Set(map.keys());
  while (remaining.size) {
    const ready = [...remaining].filter((id) =>
      incoming(id).every((e) => done.has(e.source)),
    );
    if (!ready.length) {
      issues.push("连线形成了循环，请移除循环后重试。");
      break;
    }
    ready.forEach((id) => {
      done.add(id);
      remaining.delete(id);
    });
  }
  // 每条保存路径都必须经过确认。不能仅放一个无关的确认节点。
  const reviewed = new Map();
  for (const id of done) {
    const n = map.get(id),
      ins = incoming(id);
    reviewed.set(
      id,
      n.data.kind === "review" ||
        (!["image", "video", "compose", "analyze"].includes(n.data.kind) &&
          ins.length > 0 &&
          ins.every((e) => reviewed.get(e.source))),
    );
    if (n.data.kind === "save" && !reviewed.get(id))
      issues.push(
        `“${n.data.label}”前的所有分支都必须在生成／分析后经过人工确认。`,
      );
  }
  return [...new Set(issues)];
}
export function validateRunInput(input, workflow) {
  // 原创作名称上限 100；与商品目录名称合同对齐到 256。
  requireText(input.product_name, "商品名称", 256);
  requireText(input.facts, "商品事实", 2000);
  if (!input.confirmed_facts) throw new Error("请确认商品事实后提交。");
  if (workflow.domain !== "ads" && !MODES.some((m) => m.value === input.mode))
    throw new Error("请选择有效创作类型。");
  if (!FORMAT_OPTIONS.includes(input.ratio))
    throw new Error("请选择有效输出比例。");
  if (
    !Number.isInteger(Number(input.duration)) ||
    input.duration < 3 ||
    input.duration > 30
  )
    throw new Error("时长需要是 3–30 秒的整数。");
  if (input.mode === "video" && !input.asset_ids?.length)
    throw new Error("图片生视频需要选择参考素材。");
  if (input.mode === "slideshow" && (input.asset_ids?.length || 0) < 2)
    throw new Error("实拍图片拼接至少需要选择两张图片。");
  if (
    !Number.isFinite(Number(input.budget)) ||
    input.budget < 0 ||
    input.budget > 1000
  )
    throw new Error("单次预算需要在 0–1,000 元之间。");
}
export function cents(value) {
  const amount = String(value);
  if (!/^\d+(\.\d{1,2})?$/.test(amount))
    throw new Error("金额最多支持两位小数。");
  const [integer, decimal = ""] = amount.split(".");
  const result = Number(integer) * 100 + Number(decimal.padEnd(2, "0"));
  if (!Number.isSafeInteger(result)) throw new Error("金额超出支持范围。");
  return result;
}
export function money(value) {
  return (Number(value || 0) / 100).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}
export function adMetrics(rows) {
  // 原普通数值求和缺少金额整数／溢出校验。
  // const sum=key=>rows.reduce((total,row)=>total+Number(row[key]||0),0);
  const sum = (key) =>
    rows.reduce((total, row) => {
      const value = row[key] ?? 0;
      if (!Number.isSafeInteger(value) || !Number.isSafeInteger(total + value))
        throw new Error("报表数值格式或范围异常，请核对数据。");
      return total + value;
    }, 0);
  const spend = sum("spend_cents"),
    revenue = sum("revenue_cents"),
    refund = sum("refund_cents");
  const costMissing =
    !rows.length ||
    rows.some((row) => row.cost_cents == null || row.fees_cents == null);
  const impressions = sum("impressions"),
    clicks = sum("clicks"),
    orders = sum("orders");
  return {
    spend_cents: spend,
    revenue_cents: revenue,
    refund_cents: refund,
    impressions,
    clicks,
    orders,
    ctr: impressions ? clicks / impressions : null,
    cvr: clicks ? orders / clicks : null,
    cpa_cents: orders ? Math.round(spend / orders) : null,
    roas: spend ? revenue / spend : null,
    contribution_cents: costMissing
      ? null
      : revenue - refund - sum("cost_cents") - sum("fees_cents") - spend,
    cost_missing: costMissing,
  };
}
export function diagnoseAds(rows) {
  const metric = adMetrics(rows),
    issues = [];
  if (!rows.length) issues.push("当前日期没有报表，请调整日期。");
  if (metric.cost_missing)
    issues.push("部分商品成本或履约费用缺失，无法计算贡献收益。");
  if (metric.orders < 30) issues.push("转化样本较少，当前仅建议继续观察。");
  const next = issues.length
    ? "保持预算，补齐数据后复核"
    : metric.contribution_cents < 0
      ? "检查成本和素材，预演降低预算"
      : "贡献收益为正，可预演小幅预算调整";
  return {
    metric,
    issues,
    recommendation: next,
    agents: [
      {
        name: "数据核验",
        detail: issues.length
          ? issues.join("；")
          : "期间、金额和报表维度完整。",
      },
      {
        name: "经营收益分析",
        detail:
          metric.contribution_cents == null
            ? "成本不足，未生成收益数字。"
            : `投放后贡献收益 ¥${money(metric.contribution_cents)}，已扣除演示退款、货品和履约费用。`,
      },
      {
        name: "投放效果诊断",
        detail:
          metric.roas == null
            ? "没有消费，收入回报无法计算。"
            : `广告收入回报 ${metric.roas.toFixed(2)}；不代表净利润率。`,
      },
      {
        name: "素材表现分析",
        detail:
          "建议对照现有素材与新创意，固定商品与目标，先改变一个关键变量。",
      },
      { name: "策略汇合", detail: next },
      {
        name: "风险审核",
        detail:
          "当前只生成演示方案。真实投放需要平台授权、账户限额和人工确认。",
      },
    ],
  };
}
