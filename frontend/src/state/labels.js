/**
 * QA Core 模块说明：frontend/src/state/labels.js
 * 模块职责：承载运营控制台的应用装配、状态或样式逻辑。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
/** 全站文案映射：与后端返回的枚举值一一对应，避免在组件里散落字符串。 */

export const VIEW_TITLES = {
  overview: "经营总览",
  question: "智能问答",
  catalog: "商品",
  creative: "创作工作台",
  assets: "素材库",
  creativeFlows: "流程编排",
  ads: "智能投放",
  knowledge: "知识库",
  import: "外部数据接入",
  tasks: "任务中心",
  studio: "智能体中心",
  dashboard: "运行监控",
  feedback: "反馈",
  profile: "个人中心",
  accounts: "账号管理",
};

/** One route catalogue drives both the navigation and command palette. */
/* 原导航保留：问答工作流／运行／发布／评测现在由智能体页面页签进入。
export const WORKSPACE_NAVIGATION = [
  { label: "", items: [
    { view:'overview',label:'经营总览',icon:'home',hint:'查看经营演示数据、订单与预算' },
    { view: "question", label: "问答", icon: "chat", hint: "查询业务数据和资料" },
    { view: "catalog", label: "商品", icon: "catalog", hint: "新增、编辑、导入并查询商品与库存" },
  ] },
  { label: "业务工作台", items: [
    { view: "knowledge", label: "资料", icon: "book", hint: "编辑和发布知识库" },
    { view: "import", label: "外部数据接入", icon: "import", hint: "管理外部 API 连接与同步状态" },
    { view: "tasks", label: "任务", icon: "tasks", hint: "查看导入进度" },
  ] },
  { label: "电商创作", items: [
    { view: "creative", label: "创作", icon: "spark", hint: "商品图片、视频和提示词模板" },
    { view: "assets", label: "素材库", icon: "apps", hint: "上传、分类和复用图片与视频" },
    { view: "creativeFlows", label: "流程编排", icon: "workflow", hint: "搭建创作和投放诊断流程" },
    { view: "ads", label: "智能投放", icon: "trendUp", hint: "演示报表、协同诊断与预算预演" },
  ] },
  { label: "智能协作", items: [
    { view: "studio", section: "agents", label: "智能体", icon: "agent", hint: "维护智能体版本" },
    { view: "studio", section: "workflows", label: "工作流", icon: "workflow", hint: "维护执行图与版本" },
    { view: "studio", section: "runs", label: "运行", icon: "play", hint: "查看执行记录" },
    { view: "studio", section: "releases", label: "发布", icon: "check", hint: "批准、灰度与回滚" },
    { view: "studio", section: "eval", label: "评测", icon: "gauge", hint: "查看评测基线" },
  ] },
  { label: "管理", items: [
    { view: "dashboard", label: "监控", icon: "gauge", hint: "检查服务和依赖" },
    { view: "feedback", label: "反馈", icon: "feedback", hint: "提交问题反馈" },
    { view:'profile',label:'个人中心',icon:'user',hint:'设置界面偏好和查看账号' },
  ] },
];
*/
export const WORKSPACE_NAVIGATION = [
  { label: "管理员", items: [{ view: "accounts", label: "账号管理", icon: "user", hint: "角色分配和账号状态" }] },
  {
    label: "工作台",
    items: [
      {
        view: "overview",
        label: "经营总览",
        icon: "home",
        hint: "经营数据与订单概览",
      },
      {
        view: "question",
        label: "问答",
        icon: "chat",
        hint: "查询已发布业务数据与资料",
      },
    ],
  },
  {
    label: "内容生产",
    items: [
      {
        view: "catalog",
        label: "商品",
        icon: "catalog",
        hint: "商品资料及商品、销量、库存手工上传",
      },
      {
        view: "creative",
        label: "创作",
        icon: "spark",
        hint: "图像、视频、模板与生成服务",
      },
      {
        view: "assets",
        label: "素材库",
        icon: "apps",
        hint: "上传、分类、关联商品及复用成品",
      },
      {
        view: "creativeFlows",
        label: "流程编排",
        icon: "workflow",
        hint: "创作与投放诊断流程",
      },
      {
        view: "ads",
        label: "智能投放",
        icon: "trendUp",
        hint: "报表、诊断及预算方案",
      },
    ],
  },
  {
    label: "数据与知识",
    items: [
      {
        view: "knowledge",
        label: "资料",
        icon: "book",
        hint: "编辑和发布知识库",
      },
      {
        view: "import",
        label: "外部数据接入",
        icon: "import",
        hint: "外部 API 连接、只读同步与发布",
      },
      {
        view: "tasks",
        label: "任务",
        icon: "tasks",
        hint: "统一查看导入、创作和诊断任务",
      },
    ],
  },
  {
    label: "智能协作",
    items: [
      {
        view: "studio",
        section: "agents",
        label: "智能体",
        icon: "agent",
        hint: "问答智能体、流程、运行、发布和评测",
        primaryGroup: true,
      },
      // 二级功能留在命令目录及智能体页签，左侧不重复放置。
      {
        view: "studio",
        section: "workflows",
        label: "工作流",
        icon: "workflow",
        hint: "维护问答执行图与版本",
        secondary: true,
      },
      {
        view: "studio",
        section: "runs",
        label: "运行",
        icon: "play",
        hint: "查看问答执行记录",
        secondary: true,
      },
      {
        view: "studio",
        section: "releases",
        label: "发布",
        icon: "check",
        hint: "问答候选、灰度与回滚",
        secondary: true,
      },
      {
        view: "studio",
        section: "eval",
        label: "评测",
        icon: "gauge",
        hint: "问答评测基线",
        secondary: true,
      },
    ],
  },
  {
    label: "管理",
    items: [
      {
        view: "dashboard",
        label: "监控",
        icon: "gauge",
        hint: "检查服务和依赖",
      },
      {
        view: "feedback",
        label: "反馈",
        icon: "feedback",
        hint: "提交和处理问题反馈",
      },
      {
        view: "profile",
        label: "个人中心",
        icon: "user",
        hint: "个人资料与界面偏好",
      },
    ],
  },
];

export const ANSWER_MODE_LABELS = {
  office_catalog: "商品目录快照",
  office_template: "空白办公模板",
  office_provided_table: "用户表格整理",
  local_tool: "业务数据",
  authorized_rag: "授权知识库",
  evidence_unavailable: "数据待补充",
  clarify_required: "需要补充条件",
  mixed_local_evidence_fallback: "数据与知识",
  local_retrieval: "知识检索",
  system_info: "系统说明",
  pi_general_chat: "通用问答",
  pi_local_fallback: "本地受控降级",
  product_analysis: "商品经营分析",
  controlled_metric: "受控指标",
  controlled_fact: "受控快照",
  controlled_trend: "趋势分析",
  cancelled: "已停止",
  error: "需要处理",
};

export const INTENT_LABELS = {
  office_document: "办公文件",
  structured_metric: "经营指标查询",
  rag_document: "授权资料问答",
  mixed_analysis: "数据与资料分析",
  product_query: "商品信息查询",
  product_analysis: "商品经营分析",
  order_query: "订单查询",
  finance_metric: "财务指标查询",
  expense_query: "报销单查询",
  crm_metric: "商机指标查询",
  lead_query: "商机查询",
  refund_query: "退款进度查询",
  trend_metric: "趋势分析",
  clarify: "需要补充条件",
  unavailable: "数据待补充",
  system_info: "系统说明",
  knowledge_qa: "知识问答",
};

export const RETRIEVAL_MODE_LABELS = {
  not_applicable: "本轮未使用知识库检索",
  authorized_local_tfidf: "已检索授权知识库（本地）",
  local_retrieval: "已使用本地知识检索",
  local_reranked: "已使用本地检索与重排",
};

export const CACHE_STATUS_LABELS = {
  negative_hit: "空结果缓存命中",
  stale: "有效版本缓存，后台更新",
  miss: "本轮已生成并写入短时缓存",
  hit: "已加速：复用了同一数据版本下已核验的安全结果",
  coalesced: "已合并：正在等待相同请求的安全结果",
  bypassed: "本轮未使用短时响应缓存",
};

export const TOOL_DISPLAY_NAMES = {
  get_product: "查询商品信息",
  list_inventory: "查询库存清单",
  get_product_performance: "查询商品经营表现",
  get_order_snapshot: "查询订单快照",
  query_metric: "查询经营指标",
  query_finance_metric: "查询财务指标",
  query_crm_metric: "查询商机指标",
  search_authorized_knowledge: "检索授权知识库",
  get_expense_snapshot: "查询报销单快照",
  get_lead_snapshot: "查询商机快照",
  get_refund_snapshot: "查询退款单快照",
};

export const DEGRADATION_LABELS = {
  PI_RUNTIME_UNAVAILABLE: "外部问答失败，已使用本地问答结果。",
  MISSING_PRODUCT_PERFORMANCE_SNAPSHOT:
    "当前缺少商品级经营快照，不能把目录信息当作经营结论。",
  MISSING_PRODUCT_SCOPE: "需要先确认要分析的商品。",
  MISSING_INVENTORY_SNAPSHOT: "当前没有库存快照，无法给出库存结论。",
};

export const DATA_MODE_LABELS = {
  public_synthetic_demo: "公开演示",
  mock_public_synthetic: "本地模拟（公开合成）",
  pilot_mock_public_synthetic: "本地模拟工具",
  pilot_published_data: "已发布数据",
  pilot_no_published_data: "等待发布",
  pilot_status_unavailable: "读取失败",
};

export const DOMAIN_LABELS = {
  retail_ops: "零售运营",
  finance: "财务",
  sales_crm: "销售 CRM",
  customer_service: "智能客服",
  data_analysis: "数据分析",
};

export const DOMAIN_ORDER = [
  "retail_ops",
  "finance",
  "sales_crm",
  "customer_service",
  "data_analysis",
];

export const DOMAIN_UNKNOWN = "未归类";

export const AGENT_ROLE_LABELS = {
  supervisor: "统筹",
  specialist: "专业执行",
  evidence: "证据核验",
  guard: "安全守卫",
  composer: "结果组织",
  coordinator: "统筹",
  evidence_specialist: "证据核验",
};

export const STUDIO_STATE_LABELS = {
  completed: "已完成",
  failed: "失败",
  ready: "已就绪",
  fixed_graph_ready: "固定图已就绪",
  disabled: "未启用",
  not_implemented: "未启用",
  local_single_workspace: "本机单工作区",
  qa_core: "优点智能AI辅助系统",
  pi: "Pi Agent",
  multi_agent_fixed_graph: "固定图 Agent",
  multi_agent_supervisor: "Supervisor Agent",
  mock_ephemeral: "Mock 易失记录",
  postgresql_persisted: "PostgreSQL 持久记录",
  registry_only: "代码注册表",
  draft: "候选草稿",
  evaluated: "评测已通过",
  tool_checked: "工具权限已通过",
  security_checked: "安全已通过",
  regression_checked: "回归已通过",
  awaiting_approval: "等待管理员批准",
  approved: "已批准",
  canary: "灰度中",
  active: "稳定运行",
  superseded: "已替代",
  rejected: "门禁未通过",
  rolled_back: "已回滚",
  registered: "已登记",
  CONFIGURED_NOT_VERIFIED: "已配置待验证",
};

export const FEEDBACK_CATEGORIES = [
  { value: "answer_quality", label: "回答质量" },
  { value: "routing", label: "意图或上下文" },
  { value: "evidence", label: "证据与来源" },
  { value: "data_freshness", label: "数据时效" },
  { value: "ui", label: "页面与交互" },
  { value: "other", label: "其他" },
];

export const DOCUMENT_KINDS = [
  { value: "POLICY", label: "规则政策" },
  { value: "FAQ", label: "常见问题" },
  { value: "SOP", label: "运营 SOP" },
  { value: "PRODUCT_MATERIAL", label: "商品资料" },
  { value: "METRIC_DEFINITION", label: "指标定义" },
];

export function domainLabel(domain) {
  return DOMAIN_LABELS[domain] || domain || DOMAIN_UNKNOWN;
}

export function studioStateLabel(value) {
  return STUDIO_STATE_LABELS[value] || "未知状态";
}

export function toolLabel(name) {
  return TOOL_DISPLAY_NAMES[name] || name;
}

export function answerModeLabel(mode) {
  return ANSWER_MODE_LABELS[mode] || "系统处理";
}

export function intentLabel(intent) {
  return INTENT_LABELS[intent] || "受控处理";
}
