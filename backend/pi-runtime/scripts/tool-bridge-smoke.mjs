/**
 * QA Core 模块说明：backend/pi-runtime/scripts/tool-bridge-smoke.mjs
 * 模块职责：承载 Pi 本地运行时与 RPC 桥接逻辑。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
import { callToolBridge } from "../extensions/qa-core-tool-bridge.mjs";

const result = await callToolBridge("get_product", { product_id: "P1001" });
process.stdout.write(`${JSON.stringify(result)}\n`);
if (!result.success) process.exitCode = 1;
