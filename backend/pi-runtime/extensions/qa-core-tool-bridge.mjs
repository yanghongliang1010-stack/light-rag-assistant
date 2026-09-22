/**
 * QA Core 模块说明：backend/pi-runtime/extensions/qa-core-tool-bridge.mjs
 * 模块职责：承载 Pi 本地运行时与 RPC 桥接逻辑。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
/** 仅通过本机 Unix Socket 调用 QA Core 的白名单工具。 */

import { createConnection } from "node:net";
import { randomUUID } from "node:crypto";

const MAX_RESPONSE_BYTES = 32 * 1024;
const TIMEOUT_MS = 5_000;

export async function callToolBridge(toolName, argumentsValue) {
  const socketPath = process.env.QA_CORE_PI_TOOL_BRIDGE_SOCKET;
  const policyToken = process.env.QA_CORE_PI_TOOL_POLICY_TOKEN;
  if (!socketPath) return unavailable(toolName, "TOOL_BRIDGE_NOT_CONFIGURED");
  if (!policyToken || policyToken.length > 128) {
    return unavailable(toolName, "TOOL_BRIDGE_POLICY_DENIED");
  }
  if (!toolName || typeof toolName !== "string" || !isPlainObject(argumentsValue)) {
    return unavailable(toolName, "TOOL_BRIDGE_REQUEST_INVALID");
  }

  const requestId = `pi-tool-${randomUUID()}`;
  const request = JSON.stringify({
    id: requestId,
    type: "tool_call",
    tool_name: toolName,
    arguments: argumentsValue,
    policy_token: policyToken,
  });
  if (Buffer.byteLength(request, "utf8") > MAX_RESPONSE_BYTES) {
    return unavailable(toolName, "TOOL_BRIDGE_REQUEST_INVALID");
  }

  return new Promise((resolve) => {
    let settled = false;
    let responseBuffer = "";
    const socket = createConnection(socketPath);
    const timeout = setTimeout(() => finish(unavailable(toolName, "TOOL_BRIDGE_UNAVAILABLE")), TIMEOUT_MS);

    const finish = (result) => {
      if (settled) return;
      settled = true;
      clearTimeout(timeout);
      socket.destroy();
      resolve(result);
    };

    socket.setEncoding("utf8");
    socket.once("connect", () => socket.end(`${request}\n`));
    socket.on("data", (chunk) => {
      responseBuffer += chunk;
      if (Buffer.byteLength(responseBuffer, "utf8") > MAX_RESPONSE_BYTES) {
        finish(unavailable(toolName, "TOOL_BRIDGE_RESPONSE_INVALID"));
        return;
      }
      const newline = responseBuffer.indexOf("\n");
      if (newline === -1) return;
      try {
        const response = JSON.parse(responseBuffer.slice(0, newline));
        if (response?.id !== requestId || response?.type !== "tool_result" || !isToolResult(response.result)) {
          finish(unavailable(toolName, "TOOL_BRIDGE_RESPONSE_INVALID"));
          return;
        }
        finish(response.result);
      } catch {
        finish(unavailable(toolName, "TOOL_BRIDGE_RESPONSE_INVALID"));
      }
    });
    socket.once("error", () => finish(unavailable(toolName, "TOOL_BRIDGE_UNAVAILABLE")));
    socket.once("end", () => {
      if (!settled) finish(unavailable(toolName, "TOOL_BRIDGE_UNAVAILABLE"));
    });
  });
}

function isPlainObject(value) {
  return value != null && typeof value === "object" && !Array.isArray(value);
}

function isToolResult(value) {
  return (
    isPlainObject(value) &&
    typeof value.success === "boolean" &&
    typeof value.tool_name === "string" &&
    (value.success || typeof value.error_code === "string")
  );
}

function unavailable(toolName, errorCode) {
  return { success: false, tool_name: typeof toolName === "string" ? toolName : "", error_code: errorCode };
}
