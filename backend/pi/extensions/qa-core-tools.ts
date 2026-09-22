/**
 * QA Core 模块说明：backend/pi/extensions/qa-core-tools.ts
 * 模块职责：声明 Pi 与 QA Core 的受控工具扩展。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
/** QA Core 的最小 Pi Extension：声明零售四项 + 多业务域五项只读工具合同。 */

import { Type } from "@earendil-works/pi-ai";
import { defineTool, type ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { callToolBridge } from "../../pi-runtime/extensions/qa-core-tool-bridge.mjs";

const ID_PATTERN = "^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$";
const DATE_PATTERN = "^\\d{4}-\\d{2}-\\d{2}$";

const METRIC_UNION = Type.Union([
  Type.Literal("sales_amount"),
  Type.Literal("sales_quantity"),
  Type.Literal("recorded_profit"),
  Type.Literal("recorded_profit_rate"),
  Type.Literal("expense_amount"),
  Type.Literal("lead_count"),
  Type.Literal("pipeline_amount"),
]);

function bridgeTool(name: string, label: string, description: string, parameters: object) {
  return defineTool({
    name,
    label,
    description,
    parameters,
    async execute(_toolCallId, params) {
      const result = await callToolBridge(name, params);
      return {
        content: [
          {
            type: "text" as const,
            text: JSON.stringify(result),
          },
        ],
        details: result,
      };
    },
  });
}

const queryMetric = bridgeTool(
  "query_metric",
  "查询经营指标",
  "按白名单指标和明确的业务日期范围（最多 31 天）查询当前已发布版本的聚合结果。",
  Type.Object({
    metric: METRIC_UNION,
    business_dates: Type.Array(Type.String({ pattern: DATE_PATTERN }), {
      minItems: 1,
      maxItems: 31,
    }),
  }),
);

const queryFinanceMetric = bridgeTool(
  "query_finance_metric",
  "查询财务报销指标",
  "按财务白名单指标查询当前已发布财务版本的报销金额汇总。",
  Type.Object({
    metric: Type.Literal("expense_amount"),
    business_dates: Type.Array(Type.String({ pattern: DATE_PATTERN }), {
      minItems: 1,
      maxItems: 31,
    }),
  }),
);

const queryCrmMetric = bridgeTool(
  "query_crm_metric",
  "查询 CRM 指标",
  "按 CRM 白名单指标查询当前已发布 CRM 版本的线索数或商机金额汇总。",
  Type.Object({
    metric: Type.Union([Type.Literal("lead_count"), Type.Literal("pipeline_amount")]),
    business_dates: Type.Array(Type.String({ pattern: DATE_PATTERN }), {
      minItems: 1,
      maxItems: 31,
    }),
  }),
);

const searchAuthorizedKnowledge = bridgeTool(
  "search_authorized_knowledge",
  "检索授权知识库",
  "只检索当前已发布且已授权的知识库，并返回受控摘录与版本凭证。",
  Type.Object({ question: Type.String({ minLength: 1, maxLength: 1000 }) }),
);

const getProduct = bridgeTool(
  "get_product",
  "查询商品",
  "按商品编号读取名称、价格、库存和状态。",
  Type.Object({ product_id: Type.String({ pattern: ID_PATTERN }) }),
);

const getProductPerformance = bridgeTool(
  "get_product_performance",
  "查询商品经营快照",
  "按商品编号读取商品级销量、销售额、日期范围和数据版本；不返回访客、转化率、成本或订单明细。",
  Type.Object({ product_id: Type.String({ pattern: ID_PATTERN }) }),
);

const getOrderSnapshot = bridgeTool(
  "get_order_snapshot",
  "查询订单处理快照",
  "按订单编号读取不含个人信息的订单处理字段。",
  Type.Object({ order_id: Type.String({ pattern: ID_PATTERN }) }),
);

const getExpenseSnapshot = bridgeTool(
  "get_expense_snapshot",
  "查询报销单快照",
  "按报销单编号读取已发布财务版本中的受控报销单字段。",
  Type.Object({ expense_id: Type.String({ pattern: ID_PATTERN }) }),
);

const getLeadSnapshot = bridgeTool(
  "get_lead_snapshot",
  "查询商机快照",
  "按商机编号读取已发布 CRM 版本中的受控商机字段。",
  Type.Object({ lead_id: Type.String({ pattern: ID_PATTERN }) }),
);

const getRefundSnapshot = bridgeTool(
  "get_refund_snapshot",
  "查询退款单快照",
  "按退款单编号读取已发布客服版本中的受控退款单字段。",
  Type.Object({ refund_id: Type.String({ pattern: ID_PATTERN }) }),
);

export default function qaCoreToolsExtension(pi: ExtensionAPI) {
  pi.registerTool(queryMetric);
  pi.registerTool(queryFinanceMetric);
  pi.registerTool(queryCrmMetric);
  pi.registerTool(searchAuthorizedKnowledge);
  pi.registerTool(getProduct);
  pi.registerTool(getProductPerformance);
  pi.registerTool(getOrderSnapshot);
  pi.registerTool(getExpenseSnapshot);
  pi.registerTool(getLeadSnapshot);
  pi.registerTool(getRefundSnapshot);
  pi.registerCommand("qa-core-tools", {
    description: "显示 QA Core 只读工具合同已加载状态。",
    handler: async () => {},
  });
  pi.registerCommand("qa-core-tool-probe", {
    description: "执行固定公开商品的只读桥接探针，不调用模型。",
    handler: async () => {
      const result = await callToolBridge("get_product", { product_id: "P1001" });
      pi.sendMessage(
        {
          customType: "qa-core-tool-probe",
          content: JSON.stringify(result),
          display: false,
        },
        { triggerTurn: false },
      );
    },
  });
}
