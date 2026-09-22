/**
 * QA Core 模块说明：backend/pi-runtime/scripts/rpc-gateway-smoke.mjs
 * 模块职责：承载 Pi 本地运行时与 RPC 桥接逻辑。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
import { spawn } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const scriptDirectory = dirname(fileURLToPath(import.meta.url));
const gateway = join(scriptDirectory, "rpc-gateway.mjs");
const request = { id: "qa-core-pi-gateway-smoke", type: "get_state" };
const child = spawn(process.execPath, [gateway], { stdio: ["pipe", "pipe", "pipe"] });
let stdout = "";

child.stdout.setEncoding("utf8");
child.stdout.on("data", (chunk) => {
  stdout += chunk;
});

child.stdin.end(`${JSON.stringify(request)}\n`);

const result = await new Promise((resolveResult, rejectResult) => {
  const timeout = setTimeout(() => {
    child.kill("SIGTERM");
    rejectResult(new Error("PI_RPC_GATEWAY_SMOKE_TIMEOUT"));
  }, 15_000);
  child.once("error", rejectResult);
  child.once("close", (code) => {
    clearTimeout(timeout);
    if (code !== 0) {
      rejectResult(new Error("PI_RPC_GATEWAY_SMOKE_UNAVAILABLE"));
      return;
    }
    try {
      const lines = stdout.split(/\r?\n/).filter(Boolean);
      if (lines.length !== 1) throw new Error("PI_RPC_GATEWAY_SMOKE_INVALID");
      const response = JSON.parse(lines[0]);
      if (
        response.id !== request.id ||
        response.type !== "response" ||
        response.command !== "get_state" ||
        response.success !== true
      ) {
        throw new Error("PI_RPC_GATEWAY_SMOKE_INVALID");
      }
      const hasModelDescriptor =
        typeof response.data?.modelProvider === "string" &&
        typeof response.data?.modelId === "string";
      if (response.data?.modelConfigured !== hasModelDescriptor) {
        throw new Error("PI_RPC_GATEWAY_SMOKE_INVALID");
      }
      resolveResult(response.data);
    } catch (error) {
      rejectResult(error);
    }
  });
});

console.log(JSON.stringify(result));
