import { callToolBridge } from "../extensions/qa-core-tool-bridge.mjs";

const result = await callToolBridge("get_product", { product_id: "P1001" });
process.stdout.write(`${JSON.stringify(result)}\n`);
if (!result.success) process.exitCode = 1;
