/**
 * QA Core 模块说明：backend/pi-runtime/scripts/rpc-gateway.mjs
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
const MAX_STDERR_BYTES = 4096;
const TIMEOUT_MS = 10_000;
const scriptDirectory = dirname(fileURLToPath(import.meta.url));
const runtimeRoot = resolve(scriptDirectory, "..");
const repositoryRoot = resolve(runtimeRoot, "..");
const piExecutable = join(runtimeRoot, "node_modules", ".bin", "pi");
const extensionPath = join(repositoryRoot, "pi", "extensions", "qa-core-tools.ts");

const input = await readSingleRequest();
const request = parseRequest(input);
const configDirectory = await mkdtemp(join(tmpdir(), "qa-core-pi-gateway-"));
const modelArguments = configuredModelArguments();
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
      ...modelArguments,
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
        ...(process.env.DEEPSEEK_API_KEY ? { DEEPSEEK_API_KEY: process.env.DEEPSEEK_API_KEY } : {}),
        ...(process.env.QA_CORE_PI_TOOL_BRIDGE_SOCKET
          ? { QA_CORE_PI_TOOL_BRIDGE_SOCKET: process.env.QA_CORE_PI_TOOL_BRIDGE_SOCKET }
          : {}),
      },
      stdio: ["pipe", "pipe", "pipe"],
    },
  );

  const state = await getState(child, request.id);
  const extensionLoaded = await getExtensionState(child, request.id);
  const model = modelDescriptor(state.model);
  writeResponse({
    id: request.id,
    type: "response",
    command: "get_state",
    success: true,
    data: {
      modelConfigured: model != null,
      modelProvider: model?.provider ?? null,
      modelId: model?.id ?? null,
      noBuiltinTools: true,
      noSession: state.sessionFile == null,
      offline: true,
      extensionLoaded,
    },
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
    request.type !== "get_state"
  ) {
    throw new Error("REQUEST_NOT_ALLOWED");
  }
  return request;
}

function getState(pi, requestId) {
  return new Promise((resolveState, rejectState) => {
    let stdoutBuffer = "";
    let settled = false;
    pi.stdout.setEncoding("utf8");
    pi.stderr.setEncoding("utf8");
    const onData = (chunk) => {
      stdoutBuffer += chunk;
      while (true) {
        const newlineIndex = stdoutBuffer.indexOf("\n");
        if (newlineIndex === -1) break;
        const line = stdoutBuffer.slice(0, newlineIndex).replace(/\r$/, "");
        stdoutBuffer = stdoutBuffer.slice(newlineIndex + 1);
        if (!line) continue;
        try {
          const message = JSON.parse(line);
          if (
            message.type === "response" &&
            message.command === "get_state" &&
            message.id === requestId &&
            message.success === true
          ) {
            settled = true;
            pi.stdout.off("data", onData);
            resolveState(message.data);
            return;
          }
        } catch {
          pi.stdout.off("data", onData);
          rejectState(new Error("PI_RPC_RESPONSE_INVALID"));
          return;
        }
      }
    };
    pi.stdout.on("data", onData);
    pi.stderr.on("data", () => {});
    timeoutHandle = setTimeout(() => {
      pi.kill("SIGTERM");
      rejectState(new Error("PI_RPC_TIMEOUT"));
    }, TIMEOUT_MS);
    pi.once("error", rejectState);
    pi.once("close", () => {
      if (!settled) rejectState(new Error("PI_RPC_UNAVAILABLE"));
    });
    pi.stdin.write(`${JSON.stringify({ id: requestId, type: "get_state" })}\n`);
  });
}

function getExtensionState(pi, requestId) {
  return new Promise((resolveExtension, rejectExtension) => {
    let stdoutBuffer = "";
    let settled = false;
    const commandId = `${requestId}-commands`;
    const onData = (chunk) => {
      stdoutBuffer += chunk;
      while (true) {
        const newlineIndex = stdoutBuffer.indexOf("\n");
        if (newlineIndex === -1) break;
        const line = stdoutBuffer.slice(0, newlineIndex).replace(/\r$/, "");
        stdoutBuffer = stdoutBuffer.slice(newlineIndex + 1);
        if (!line) continue;
        try {
          const message = JSON.parse(line);
          if (
            message.type === "response" &&
            message.command === "get_commands" &&
            message.id === commandId &&
            message.success === true &&
            Array.isArray(message.data?.commands)
          ) {
            settled = true;
            pi.stdout.off("data", onData);
            pi.stdin.end();
            resolveExtension(message.data.commands.some((item) => item?.name === "qa-core-tools"));
            return;
          }
        } catch {
          pi.stdout.off("data", onData);
          rejectExtension(new Error("PI_RPC_RESPONSE_INVALID"));
          return;
        }
      }
    };
    pi.stdout.on("data", onData);
    pi.once("error", rejectExtension);
    pi.once("close", () => {
      if (!settled) rejectExtension(new Error("PI_RPC_UNAVAILABLE"));
    });
    pi.stdin.write(`${JSON.stringify({ id: commandId, type: "get_commands" })}\n`);
  });
}

function modelDescriptor(model) {
  if (!model || typeof model !== "object") return null;
  const provider = typeof model.provider === "string" ? model.provider.trim() : "";
  const id = typeof model.id === "string" ? model.id.trim() : "";
  if (
    !provider ||
    !id ||
    provider === "unknown" ||
    id === "unknown" ||
    provider.length > 128 ||
    id.length > 256
  ) {
    return null;
  }
  return { provider, id };
}

function configuredModelArguments() {
  const provider = process.env.QA_CORE_PI_MODEL_PROVIDER?.trim() ?? "";
  const modelId = process.env.QA_CORE_PI_MODEL_ID?.trim() ?? "";
  if (!provider && !modelId) return [];
  if (
    provider !== "deepseek" ||
    modelId !== "deepseek-v4-flash" ||
    !process.env.DEEPSEEK_API_KEY?.trim()
  ) {
    throw new Error("MODEL_CONFIGURATION_INVALID");
  }
  return ["--provider", provider, "--model", modelId];
}

function writeResponse(response) {
  process.stdout.write(`${JSON.stringify(response)}\n`);
}
