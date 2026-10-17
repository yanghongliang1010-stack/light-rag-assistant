/** 集中公开合成数据：不读取真实业务、不发送外部请求。 */
import { CONTRACT_VERSION } from "./contract.js";
const demoPath = (file) => `${import.meta.env?.BASE_URL || "/static/"}creative-demo/${file}`;
export const DEMO_PRODUCTS = [
  {
    id: "demo-bottle",
    name: "轻行随身保温杯",
    facts: "雾蓝色杯身；旋盖；便携提环。外观和材质以实拍为准。",
    image: demoPath("bottle.svg"),
  },
  {
    id: "demo-bag",
    name: "日常帆布手提包",
    facts: "米色包身；双提手；日常收纳用途。",
    image: demoPath("bag.svg"),
  },
  {
    id: "demo-candle",
    name: "暮色香氛蜡烛",
    facts: "琥珀色玻璃容器；木色杯盖；家居摆放。",
    image: demoPath("candle.svg"),
  },
];
export const MODEL_OPTIONS = [
  { id: "demo", name: "本机示例生成器", configured: true },
  { id: "wan", name: "阿里云万相 · 尚未配置", configured: false },
  {
    id: "seedance",
    name: "火山 Seedream／Seedance · 尚未配置",
    configured: false,
  },
  { id: "runway", name: "Runway · 尚未配置", configured: false },
];
export const SEED_CATEGORIES = [
  "商品原图",
  "生成图片",
  "生成视频",
  "宣传成品",
  "背景与声音",
];
export const SEED_ASSETS = DEMO_PRODUCTS.map((p, index) => ({
  id: `asset-seed-${index}`,
  name: p.name + " · 示例图",
  type: "image",
  category: "商品原图",
  tags: ["示例", "商品展示"],
  product_id: p.id,
  product_name: p.name,
  url: p.image,
  source: "demo",
  source_label: "本项目公开示例",
  rights: "自制示例，可在本项目演示中使用",
  status: "ready",
  favorite: false,
  archived: false,
  size: 0,
}));
export const SEED_TEMPLATES = [
  [
    "template-white",
    "商品白底图",
    "image",
    "主体：{{product}}。确认事实：{{facts}}。纯净白色背景，柔和布光，主体居中，{{ratio}} 构图。不新增配件或改变商品结构。",
  ],
  [
    "template-lifestyle",
    "生活场景图",
    "image",
    "商品 {{product}}，事实 {{facts}}。场景：{{background}}；风格：{{style}}。自然柔光，{{ratio}} 构图。商品外观以参考素材为准。",
  ],
  [
    "template-campaign",
    "活动宣传图",
    "image",
    "围绕 {{product}} 和确认信息 {{facts}} 设计 {{style}} 宣传画面；{{background}}；{{ratio}}。活动文字留白，价格在后期排版。",
  ],
  [
    "template-motion",
    "商品动态展示",
    "video",
    "以 {{product}} 的选定参考图片为依据，保持 {{facts}}。{{motion}}，{{background}}，{{style}}；{{duration}} 秒，{{ratio}}。不展示没有依据的背面。",
  ],
  [
    "template-promo",
    "卖点宣传短片",
    "promo",
    "商品：{{product}}。事实：{{facts}}。{{duration}} 秒、{{ratio}}、{{style}}。开头展示商品，中段解释已确认卖点，结尾留出品牌文字位置。背景：{{background}}；镜头：{{motion}}。",
  ],
  [
    "template-slides",
    "实拍多图展示",
    "slideshow",
    "使用 {{product}} 的已选实拍，按顺序展示 {{facts}}。{{duration}} 秒，{{ratio}}，缓慢平移和淡入淡出，字幕只使用确认后的文案。",
  ],
].map(([id, name, mode, body]) => ({
  id,
  name,
  mode,
  body,
  version: 1,
  archived: false,
  source: "内置原创模板",
  license: "本项目内置模板",
  description: "复制后可修改；已有运行固定原版本。",
}));
function flow(id, name, mode, kinds, domain = "creative") {
  const nodes = kinds.map((kind, index) => ({
    id: `n${index}`,
    type: "creative",
    position: { x: index * 208, y: 64 },
    data: {
      kind,
      label: {
        input: "商品与素材",
        prompt: "提示词模板",
        image: "生成图片",
        video: "生成视频",
        compose: "剪辑合成",
        analyze: "投放诊断",
        review: "人工确认",
        save: "保存结果",
      }[kind],
      config: {},
    },
  }));
  return {
    id,
    name,
    mode,
    domain,
    version: 1,
    status: "published",
    builtin: true,
    archived: false,
    schema_version: CONTRACT_VERSION,
    nodes,
    edges: nodes.slice(1).map((n, i) => ({
      id: `e${i}`,
      source: nodes[i].id,
      target: n.id,
      sourceHandle: "output",
      targetHandle: "input",
      type: "smoothstep",
    })),
  };
}
export const SEED_WORKFLOWS = [
  flow("flow-image", "商品文字营销图", "image", [
    "input",
    "prompt",
    "image",
    "review",
    "save",
  ]),
  flow("flow-video", "商品图片动态视频", "video", [
    "input",
    "prompt",
    "video",
    "review",
    "save",
  ]),
  flow("flow-promo", "活动宣传短片", "promo", [
    "input",
    "prompt",
    "image",
    "video",
    "compose",
    "review",
    "save",
  ]),
  flow("flow-slideshow", "实拍图片拼接", "slideshow", [
    "input",
    "compose",
    "review",
    "save",
  ]),
  flow(
    "flow-live",
    "直播投放诊断",
    "ads",
    ["input", "analyze", "review", "save"],
    "ads",
  ),
  flow(
    "flow-commerce",
    "商品广告优化",
    "ads",
    ["input", "analyze", "review", "save"],
    "ads",
  ),
];
// 原投放默认流程是单分析节点；在同一图合同中展开有界并行角色。
for (const workflow of SEED_WORKFLOWS.filter((w) => w.domain === "ads")) {
  const labels = [
    "账户与数据快照",
    "数据核验",
    "经营收益分析",
    "投放效果诊断",
    "素材表现分析",
    "策略与风险汇合",
    "人工确认",
    "保存诊断报告",
  ];
  workflow.nodes = labels.map((label, i) => ({
    id: `n${i}`,
    type: "creative",
    position: {
      x: (i < 2 ? i : i < 5 ? 2 : i - 2) * 195,
      y: i >= 2 && i <= 4 ? 55 + (i - 2) * 120 : 55,
    },
    data: {
      kind:
        i === 0 ? "input" : i === 6 ? "review" : i === 7 ? "save" : "analyze",
      label,
      config: {
        role:
          i === 1
            ? 0
            : i === 2
              ? 1
              : i === 3
                ? 2
                : i === 4
                  ? 3
                  : i === 5
                    ? 4
                    : null,
      },
    },
  }));
  workflow.edges = [
    [0, 1],
    [1, 2],
    [1, 3],
    [1, 4],
    [2, 5],
    [3, 5],
    [4, 5],
    [5, 6],
    [6, 7],
  ].map(([a, b], i) => ({
    id: `e${i}`,
    source: `n${a}`,
    target: `n${b}`,
    sourceHandle: "output",
    targetHandle: "input",
    type: "smoothstep",
  }));
}
export const CAMPAIGNS = [
  {
    id: "campaign-live",
    name: "随身保温杯 · 直播引流",
    channel: "千川演示",
    scene: "live",
    product_id: "demo-bottle",
    asset_id: "asset-seed-0",
    budget_cents: 180000,
    status: "active",
    version: 1,
  },
  {
    id: "campaign-bag",
    name: "帆布包 · 商品推广",
    channel: "商品广告演示",
    scene: "commerce",
    product_id: "demo-bag",
    asset_id: "asset-seed-1",
    budget_cents: 120000,
    status: "active",
    version: 1,
  },
  {
    id: "campaign-candle",
    name: "香氛蜡烛 · 新素材测试",
    channel: "商品广告演示",
    scene: "commerce",
    product_id: "demo-candle",
    asset_id: "asset-seed-2",
    budget_cents: 80000,
    status: "paused",
    version: 1,
  },
];
export function seedReports() {
  const rows = [];
  const today = new Date();
  today.setHours(12, 0, 0, 0);
  for (let day = 0; day < 21; day++) {
    const date = new Date(today);
    date.setDate(date.getDate() - day);
    const dateKey = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
    CAMPAIGNS.forEach((c, i) => {
      const factor = 1 + ((day * 7 + i * 3) % 11) / 10,
        spend = Math.round((i + 2) * 8200 * factor),
        orders = Math.round((i + 3) * 7 * factor),
        revenue = orders * (i === 0 ? 8900 : i === 1 ? 12900 : 6900);
      rows.push({
        id: `${c.id}-${dateKey}`,
        campaign_id: c.id,
        date: dateKey,
        spend_cents: spend,
        impressions: Math.round(spend * 1.8),
        clicks: Math.round(spend * 0.045),
        orders,
        revenue_cents: revenue,
        refund_cents: Math.round(revenue * 0.06),
        cost_cents: i === 2 ? null : Math.round(revenue * 0.38),
        fees_cents: Math.round(revenue * 0.13),
        currency: "CNY",
        timezone: "Asia/Shanghai",
        attribution: "演示点击归因，非真实平台口径",
      });
    });
  }
  return rows;
}
export const PLUGIN_CANDIDATES = [
  {
    name: "万相提示词优化 Skill",
    type: "提示词方法",
    publisher: "阿里云官方",
    url: "https://help.aliyun.com/zh/model-studio/wan3-video-generation-prompt-guide",
    description: "官方提供提示词优化包；本次仅登记候选，包内许可需要核实。",
  },
  {
    name: "TongYi AIGC",
    type: "模型工具",
    publisher: "Dify 市场第三方",
    url: "https://marketplace.dify.ai/plugin/sawyer-shi/tongyi_aigc",
    description: "图片与视频工具候选；需要 Dify 插件环境和阿里云凭据。",
  },
  {
    name: "Seedream AIGC",
    type: "模型工具",
    publisher: "Dify 市场第三方",
    url: "https://marketplace.dify.ai/plugin/sawyer-shi/seedream_aigc",
    description: "Seedream／Seedance 候选；依赖、许可及账户能力需分别核实。",
  },
  {
    name: "ComfyUI",
    type: "本地生成",
    publisher: "Dify 官方插件",
    url: "https://marketplace.dify.ai/plugin/langgenius/comfyui",
    description: "连接本地 ComfyUI；需要另行准备硬件、模型及运行环境。",
  },
];
