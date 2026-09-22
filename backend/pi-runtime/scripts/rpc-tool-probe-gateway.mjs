/**
 * QA Core 模块说明：backend/pi-runtime/scripts/rpc-tool-probe-gateway.mjs
 * 模块职责：承载 Pi 本地运行时与 RPC 桥接逻辑。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const MAX_REQUEST_BYTES = 2048;
const MAX_RESPONSE_BYTES = 32 * 1024;
const TIMEOUT_MS = 10_000;
const scriptDirectory = dirname(fileURLToPath(import.meta.url));
const runtimeRoot = resolve(scriptDirectory, "..");
const repositoryRoot = resolve(runtimeRoot, "..");
const piExecutable = join(runtimeRoot, "node_modules", ".bin", "pi");
const extensionPath = join(repositoryRoot, "pi", "extensions", "qa-core-tools.ts");

const request = parseRequest(await readSingleRequest());
const configDirectory = await mkdtemp(join(tmpdir(), "qa-core-pi-tool-probe-"));
let child;
let timeoutHandle;

try {
  child = spawn(
    piExecutable,
    [
      "--mode",
      "rpc",
      "--no-session",
      "--no-builtin-tools",
      "--extension",
      extensionPath,
      "--no-extensions",
      "--no-skills",
      "--no-prompt-templates",
      "--no-context-files",
      "--no-approve",
    ],
    {
      cwd: runtimeRoot,
      env: {
        HOME: process.env.HOME ?? "",
        LANG: process.env.LANG ?? "C.UTF-8",
        LC_CTYPE: process.env.LC_CTYPE ?? "C.UTF-8",
        PATH: process.env.PATH ?? "",
        TMPDIR: process.env.TMPDIR ?? tmpdir(),
        PI_CODING_AGENT_DIR: configDirectory,
        PI_OFFLINE: "1",
        PI_SKIP_VERSION_CHECK: "1",
        PI_TELEMETRY: "0",
        ...(process.env.QA_CORE_PI_TOOL_BRIDGE_SOCKET
          ? { QA_CORE_PI_TOOL_BRIDGE_SOCKET: process.env.QA_CORE_PI_TOOL_BRIDGE_SOCKET }
          : {}),
        ...(process.env.QA_CORE_PI_TOOL_POLICY_TOKEN
          ? { QA_CORE_PI_TOOL_POLICY_TOKEN: process.env.QA_CORE_PI_TOOL_POLICY_TOKEN }
          : {}),
      },
      stdio: ["pipe", "pipe", "pipe"],
    },
  );

  const result = await runProbe(child, request.id);
  writeResponse({
    id: request.id,
    type: "response",
    command: "tool_probe",
    success: true,
    data: { result },
  });
} catch {
  process.exitCode = 1;
} finally {
  if (timeoutHandle) clearTimeout(timeoutHandle);
  if (child && child.exitCode == null && child.signalCode == null) child.kill("SIGTERM");
  await rm(configDirectory, { force: true, recursive: true });
}

async function readSingleRequest() {
  let input = "";
  for await (const chunk of process.stdin) {
    input += chunk;
    if (Buffer.byteLength(input, "utf8") > MAX_REQUEST_BYTES) throw new Error("REQUEST_TOO_LARGE");
  }
  const lines = input.split(/\r?\n/).filter(Boolean);
  if (lines.length !== 1) throw new Error("REQUEST_INVALID");
  return lines[0];
}

function parseRequest(input) {
  let request;
  try {
    request = JSON.parse(input);
  } catch {
    throw new Error("REQUEST_INVALID");
  }
  if (
    !request ||
    typeof request !== "object" ||
    typeof request.id !== "string" ||
    request.id.length === 0 ||
    request.type !== "tool_probe"
  ) {
    throw new Error("REQUEST_NOT_ALLOWED");
  }
  return request;
}

function runProbe(pi, requestId) {
  return new Promise((resolveProbe, rejectProbe) => {
    const promptId = `${requestId}-prompt`;
    const messagesId = `${requestId}-messages`;
    let stdoutBuffer = "";
    let settled = false;
    const finish = (result) => {
      if (settled) return;
      settled = true;
      pi.stdin.end();
      resolveProbe(result);
    };
    const fail = () => {
      if (settled) return;
      settled = true;
      rejectProbe(new Error("PI_TOOL_PROBE_UNAVAILABLE"));
    };
    const onData = (chunk) => {
      stdoutBuffer += chunk;
      if (Buffer.byteLength(stdoutBuffer, "utf8") > MAX_RESPONSE_BYTES) {
        fail();
        return;
      }
      while (true) {
        const newlineIndex = stdoutBuffer.indexOf("\n");
        if (newlineIndex === -1) return;
        const line = stdoutBuffer.slice(0, newlineIndex).replace(/\r$/, "");
        stdoutBuffer = stdoutBuffer.slice(newlineIndex + 1);
        if (!line) continue;
        let message;
        try {
          message = JSON.parse(line);
        } catch {
          fail();
          return;
        }
        if (message.type !== "response" || message.success !== true) continue;
        if (message.id === promptId && message.command === "prompt") {
          pi.stdin.write(`${JSON.stringify({ id: messagesId, type: "get_messages" })}\n`);
          continue;
        }
        if (message.id === messagesId && message.command === "get_messages") {
          const result = readProbeResult(message.data?.messages);
          if (result) finish(result);
          else fail();
          return;
        }
      }
    };

    pi.stdout.setEncoding("utf8");
    pi.stderr.setEncoding("utf8");
    pi.stdout.on("data", onData);
    pi.stderr.on("data", () => {});
    pi.once("error", fail);
    pi.once("close", () => {
      if (!settled) fail();
    });
    timeoutHandle = setTimeout(() => {
      pi.kill("SIGTERM");
      fail();
    }, TIMEOUT_MS);
    pi.stdin.write(`${JSON.stringify({ id: promptId, type: "prompt", message: "/qa-core-tool-probe" })}\n`);
  });
}

function readProbeResult(messages) {
  if (!Array.isArray(messages)) return null;
  const probeMessage = messages.find(
    (message) => message?.role === "custom" && message?.customType === "qa-core-tool-probe",
  );
  if (!probeMessage || typeof probeMessage.content !== "string") return null;
  try {
    const result = JSON.parse(probeMessage.content);
    if (
      result &&
      typeof result === "object" &&
      result.success === true &&
      result.tool_name === "get_product" &&
      result.data &&
      typeof result.data === "object"
    ) {
      return result;
    }
  } catch {}
  return null;
}

function writeResponse(response) {
  process.stdout.write(`${JSON.stringify(response)}\n`);
}
