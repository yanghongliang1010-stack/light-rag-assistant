/**
 * QA Core 模块说明：backend/pi-runtime/scripts/rpc-model-probe-gateway.mjs
 * 模块职责：承载 Pi 本地运行时与 RPC 桥接逻辑。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const MAX_REQUEST_BYTES = 1024;
const MAX_STDERR_BYTES = 4096;
const TIMEOUT_MS = 30_000;
const EXPECTED_REPLY = "QA_CORE_PI_PUBLIC_SYNTHETIC_OK";
const FIXED_PROMPT = `Reply with exactly ${EXPECTED_REPLY} and nothing else.`;
const FIXED_SYSTEM_PROMPT =
  "You are a QA Core external-model connectivity probe. Return the required fixed token only. Do not use tools or request more information.";
const scriptDirectory = dirname(fileURLToPath(import.meta.url));
const runtimeRoot = resolve(scriptDirectory, "..");
const piExecutable = join(runtimeRoot, "node_modules", ".bin", "pi");

const input = await readSingleRequest();
const request = parseRequest(input);
const configDirectory = await mkdtemp(join(tmpdir(), "qa-core-pi-model-probe-"));
let child;
let timeoutHandle;

try {
  const model = configuredModel();
  child = spawn(
    piExecutable,
    [
      "--mode",
      "rpc",
      "--no-session",
      "--no-tools",
      "--no-extensions",
      "--no-skills",
      "--no-prompt-templates",
      "--no-context-files",
      "--no-approve",
      "--thinking",
      "off",
      "--system-prompt",
      FIXED_SYSTEM_PROMPT,
      "--provider",
      model.provider,
      "--model",
      model.modelId,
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
        PI_SKIP_VERSION_CHECK: "1",
        PI_TELEMETRY: "0",
        DEEPSEEK_API_KEY: process.env.DEEPSEEK_API_KEY,
      },
      stdio: ["pipe", "pipe", "pipe"],
    },
  );
  const events = await runFixedSyntheticTurn(child, request.id);
  writeResponse({
    id: request.id,
    type: "response",
    command: "public_synthetic_model_probe",
    success: true,
    data: {
      provider: model.provider,
      modelId: model.modelId,
      responseConfirmed: true,
      events,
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
    request.type !== "public_synthetic_model_probe" ||
    Object.keys(request).some((key) => key !== "id" && key !== "type")
  ) {
    throw new Error("REQUEST_NOT_ALLOWED");
  }
  return request;
}

function configuredModel() {
  if (
    process.env.QA_CORE_PI_MODEL_PROVIDER !== "deepseek" ||
    process.env.QA_CORE_PI_MODEL_ID !== "deepseek-v4-flash" ||
    !process.env.DEEPSEEK_API_KEY?.trim()
  ) {
    throw new Error("MODEL_CONFIGURATION_INVALID");
  }
  return { provider: "deepseek", modelId: "deepseek-v4-flash" };
}

function runFixedSyntheticTurn(pi, requestId) {
  return new Promise((resolveTurn, rejectTurn) => {
    let stdoutBuffer = "";
    let settled = false;
    let finalReply = null;
    const events = [];
    const settle = () => {
      if (settled) return;
      settled = true;
      pi.stdout.off("data", onData);
      if (finalReply !== EXPECTED_REPLY) {
        rejectTurn(new Error("MODEL_REPLY_INVALID"));
        return;
      }
      if (events.join(",") !== "agent_start,agent_end,agent_settled") {
        rejectTurn(new Error("MODEL_EVENT_SEQUENCE_INVALID"));
        return;
      }
      resolveTurn(events);
    };
    const onData = (chunk) => {
      stdoutBuffer += chunk;
      while (true) {
        const newlineIndex = stdoutBuffer.indexOf("\n");
        if (newlineIndex === -1) break;
        const line = stdoutBuffer.slice(0, newlineIndex).replace(/\r$/, "");
        stdoutBuffer = stdoutBuffer.slice(newlineIndex + 1);
        if (!line) continue;
        let message;
        try {
          message = JSON.parse(line);
        } catch {
          rejectTurn(new Error("PI_RPC_RESPONSE_INVALID"));
          return;
        }
        if (message.type === "response" && message.id === requestId && message.command === "prompt") {
          if (message.success !== true) rejectTurn(new Error("MODEL_PROMPT_REJECTED"));
          continue;
        }
        if (message.type === "message_end" && message.message?.role === "assistant") {
          finalReply = assistantText(message.message);
          continue;
        }
        if (message.type === "agent_start" || message.type === "agent_end" || message.type === "agent_settled") {
          events.push(message.type);
          if (message.type === "agent_settled") settle();
        }
      }
    };
    pi.stdout.setEncoding("utf8");
    pi.stderr.setEncoding("utf8");
    pi.stdout.on("data", onData);
    pi.stderr.on("data", () => {});
    pi.once("error", rejectTurn);
    pi.once("close", () => {
      if (!settled) rejectTurn(new Error("PI_RPC_UNAVAILABLE"));
    });
    timeoutHandle = setTimeout(() => {
      pi.kill("SIGTERM");
      rejectTurn(new Error("PI_RPC_TIMEOUT"));
    }, TIMEOUT_MS);
    pi.stdin.write(`${JSON.stringify({ id: requestId, type: "prompt", message: FIXED_PROMPT })}\n`);
  });
}

function assistantText(message) {
  if (!Array.isArray(message.content)) return "";
  return message.content
    .filter((part) => part?.type === "text" && typeof part.text === "string")
    .map((part) => part.text)
    .join("")
    .trim();
}

function writeResponse(response) {
  process.stdout.write(`${JSON.stringify(response)}\n`);
}
