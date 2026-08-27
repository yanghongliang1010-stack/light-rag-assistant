/** QA Core 的最小 Pi Extension：只声明既有的四项只读工具合同。 */

import { Type } from "@earendil-works/pi-ai";
import { defineTool, type ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { callToolBridge } from "../../pi-runtime/extensions/qa-core-tool-bridge.mjs";

const ID_PATTERN = "^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$";
const DATE_PATTERN = "^\\d{4}-\\d{2}-\\d{2}$";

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
  "按白名单指标和一至两个明确业务日期查询当前已发布版本的聚合结果。",
  Type.Object({
    metric: Type.Union([
      Type.Literal("sales_amount"),
      Type.Literal("sales_quantity"),
      Type.Literal("recorded_profit"),
      Type.Literal("recorded_profit_rate"),
    ]),
    business_dates: Type.Array(Type.String({ pattern: DATE_PATTERN }), { minItems: 1, maxItems: 2 }),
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

const getOrderSnapshot = bridgeTool(
  "get_order_snapshot",
  "查询订单处理快照",
  "按订单编号读取不含个人信息的订单处理字段。",
  Type.Object({ order_id: Type.String({ pattern: ID_PATTERN }) }),
);

export default function qaCoreToolsExtension(pi: ExtensionAPI) {
  pi.registerTool(queryMetric);
  pi.registerTool(searchAuthorizedKnowledge);
  pi.registerTool(getProduct);
  pi.registerTool(getOrderSnapshot);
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
