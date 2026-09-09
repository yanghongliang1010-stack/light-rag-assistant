import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

/**
 * 受控业务单轮回合 sidecar。
 *
 * Pi 以单轮、无会话、无内置工具、显式 QA Core Extension 和 DeepSeek
 * Provider 启动；请求只能携带固定问题与受控外发域声明，不允许调用方
 * 注入系统提示、工具清单或任意字段。模型可自主调用 Extension 声明的
 * 只读工具，工具经 Unix Socket 桥接由 Python 端 ToolRegistry 执行。
 * 事件（含工具名与调用 ID）与最终回答回传 Python；回答只出现在本
 * 进程输出中，不落盘、不入日志。
 */
const MAX_REQUEST_BYTES = 2048;
const MAX_RESPONSE_BYTES = 64 * 1024;
const TIMEOUT_MS = 60_000;
const FIXED_SYSTEM_PROMPT =
  "你是 QA Core 的受控业务问答执行器。只能使用提供的只读工具获取事实，回答必须只基于工具返回结果，不能编造数字、字段或结论；没有工具结果支持的内容不要回答。不得声称单位、币种、税率或任何工具结果未提供的字段；无法从工具结果确认的信息一律不要写。";
const ALLOWED_DOMAINS = new Set(["public_synthetic", "uci"]);
const scriptDirectory = dirname(fileURLToPath(import.meta.url));
const runtimeRoot = resolve(scriptDirectory, "..");
const repositoryRoot = resolve(runtimeRoot, "..");
const piExecutable = join(runtimeRoot, "node_modules", ".bin", "pi");
const extensionPath = join(repositoryRoot, ".pi", "extensions", "qa-core-tools.ts");

const input = await readSingleRequest();
const request = parseRequest(input);
const configDirectory = await mkdtemp(join(tmpdir(), "qa-core-pi-business-turn-"));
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
      "--no-builtin-tools",
      "--extension",
      extensionPath,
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
        ...(process.env.QA_CORE_PI_TOOL_BRIDGE_SOCKET
          ? { QA_CORE_PI_TOOL_BRIDGE_SOCKET: process.env.QA_CORE_PI_TOOL_BRIDGE_SOCKET }
          : {}),
      },
      stdio: ["pipe", "pipe", "pipe"],
    },
  );
  const turn = await runBusinessTurn(child, request);
  writeResponse({
    id: request.id,
    type: "response",
    command: "business_single_turn",
    success: true,
    data: {
      provider: model.provider,
      modelId: model.modelId,
      outboundDomain: request.outboundDomain,
      events: turn.events,
      replyText: turn.replyText,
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
  let inputText = "";
  for await (const chunk of process.stdin) {
    inputText += chunk;
    if (Buffer.byteLength(inputText, "utf8") > MAX_REQUEST_BYTES) throw new Error("REQUEST_TOO_LARGE");
  }
  const lines = inputText.split(/\r?\n/).filter(Boolean);
  if (lines.length !== 1) throw new Error("REQUEST_INVALID");
  return lines[0];
}

function parseRequest(inputText) {
  let request;
  try {
    request = JSON.parse(inputText);
  } catch {
    throw new Error("REQUEST_INVALID");
  }
  const allowedKeys = new Set(["id", "type", "outbound_domain", "question"]);
  if (
    !request ||
    typeof request !== "object" ||
    typeof request.id !== "string" ||
    request.id.length === 0 ||
    request.type !== "business_single_turn" ||
    Object.keys(request).some((key) => !allowedKeys.has(key)) ||
    typeof request.outbound_domain !== "string" ||
    !ALLOWED_DOMAINS.has(request.outbound_domain) ||
    typeof request.question !== "string" ||
    request.question.trim().length === 0 ||
    request.question.length > 1000
  ) {
    throw new Error("REQUEST_NOT_ALLOWED");
  }
  return { id: request.id, outboundDomain: request.outbound_domain, question: request.question };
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

function runBusinessTurn(pi, request) {
  return new Promise((resolveTurn, rejectTurn) => {
    let stdoutBuffer = "";
    let settled = false;
    let replyText = null;
    const events = [];
    const settle = () => {
      if (settled) return;
      settled = true;
      pi.stdout.off("data", onData);
      if (!replyText || !replyText.trim()) {
        rejectTurn(new Error("MODEL_REPLY_INVALID"));
        return;
      }
      const names = events.filter((event) => event.type === "tool_execution_start")
        .map((event) => event.toolName);
      if (new Set(names).size !== names.length) {
        rejectTurn(new Error("TOOL_CALLS_NOT_UNIQUE"));
        return;
      }
      resolveTurn({ events, replyText });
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
        if (message.type === "response" && message.id === request.id && message.command === "prompt") {
          if (message.success !== true) rejectTurn(new Error("MODEL_PROMPT_REJECTED"));
          continue;
        }
        if (message.type === "message_end" && message.message?.role === "assistant") {
          replyText = assistantText(message.message);
          continue;
        }
        if (message.type === "agent_start" || message.type === "agent_end" || message.type === "agent_settled") {
          events.push({ type: message.type });
          if (message.type === "agent_settled") settle();
        }
        if (
          (message.type === "tool_execution_start" || message.type === "tool_execution_end") &&
          typeof message.toolName === "string" &&
          typeof message.toolCallId === "string"
        ) {
          events.push({
            type: message.type,
            toolName: message.toolName,
            toolCallId: message.toolCallId,
            isError: message.isError === true,
          });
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
    pi.stdin.write(
      `${JSON.stringify({ id: request.id, type: "prompt", message: request.question })}\n`,
    );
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
