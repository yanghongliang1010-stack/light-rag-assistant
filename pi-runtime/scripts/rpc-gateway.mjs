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
const piExecutable = join(runtimeRoot, "node_modules", ".bin", "pi");

const input = await readSingleRequest();
const request = parseRequest(input);
const configDirectory = await mkdtemp(join(tmpdir(), "qa-core-pi-gateway-"));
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
      },
      stdio: ["pipe", "pipe", "pipe"],
    },
  );

  const state = await getState(child, request.id);
  writeResponse({
    id: request.id,
    type: "response",
    command: "get_state",
    success: true,
    data: {
      modelConfigured: state.model != null,
      noBuiltinTools: true,
      noSession: state.sessionFile == null,
      offline: true,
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
    let stderrSize = 0;
    let matchingResponse = null;
    pi.stdout.setEncoding("utf8");
    pi.stderr.setEncoding("utf8");
    pi.stdout.on("data", (chunk) => {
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
            matchingResponse = message;
            pi.stdin.end();
          }
        } catch {
          rejectState(new Error("PI_RPC_RESPONSE_INVALID"));
        }
      }
    });
    pi.stderr.on("data", (chunk) => {
      stderrSize = Math.min(MAX_STDERR_BYTES, stderrSize + Buffer.byteLength(chunk, "utf8"));
    });
    timeoutHandle = setTimeout(() => {
      pi.kill("SIGTERM");
      rejectState(new Error("PI_RPC_TIMEOUT"));
    }, TIMEOUT_MS);
    pi.once("error", rejectState);
    pi.once("close", (code) => {
      if (matchingResponse?.data && code === 0) resolveState(matchingResponse.data);
      else rejectState(new Error("PI_RPC_UNAVAILABLE"));
    });
    pi.stdin.write(`${JSON.stringify({ id: requestId, type: "get_state" })}\n`);
  });
}

function writeResponse(response) {
  process.stdout.write(`${JSON.stringify(response)}\n`);
}
