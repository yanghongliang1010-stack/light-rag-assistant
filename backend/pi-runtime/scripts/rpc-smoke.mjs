/**
 * QA Core 模块说明：backend/pi-runtime/scripts/rpc-smoke.mjs
 * 模块职责：承载 Pi 本地运行时与 RPC 桥接逻辑。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const scriptDirectory = dirname(fileURLToPath(import.meta.url));
const runtimeRoot = resolve(scriptDirectory, "..");
const piExecutable = join(runtimeRoot, "node_modules", ".bin", "pi");
const configDirectory = await mkdtemp(join(tmpdir(), "qa-core-pi-phase0-"));
const requestId = "qa-core-pi-phase0-get-state";

const childEnvironment = {
  HOME: process.env.HOME,
  LANG: process.env.LANG ?? "C.UTF-8",
  LC_CTYPE: process.env.LC_CTYPE ?? "C.UTF-8",
  PATH: process.env.PATH ?? "",
  PI_CODING_AGENT_DIR: configDirectory,
  PI_OFFLINE: "1",
  PI_SKIP_VERSION_CHECK: "1",
  PI_TELEMETRY: "0",
  TMPDIR: process.env.TMPDIR ?? tmpdir(),
};

const argumentsList = [
  "--mode",
  "rpc",
  "--no-session",
  "--no-builtin-tools",
  "--no-extensions",
  "--no-skills",
  "--no-prompt-templates",
  "--no-context-files",
  "--no-approve",
];

let child;
let timeoutHandle;

try {
  child = spawn(piExecutable, argumentsList, {
    cwd: runtimeRoot,
    env: childEnvironment,
    stdio: ["pipe", "pipe", "pipe"],
  });

  let stdoutBuffer = "";
  let stderrBuffer = "";
  let matchingResponse = null;

  child.stdout.setEncoding("utf8");
  child.stderr.setEncoding("utf8");

  child.stdout.on("data", (chunk) => {
    stdoutBuffer += chunk;

    while (true) {
      const newlineIndex = stdoutBuffer.indexOf("\n");
      if (newlineIndex === -1) {
        break;
      }

      let line = stdoutBuffer.slice(0, newlineIndex);
      stdoutBuffer = stdoutBuffer.slice(newlineIndex + 1);
      if (line.endsWith("\r")) {
        line = line.slice(0, -1);
      }
      if (!line) {
        continue;
      }

      const message = JSON.parse(line);
      if (
        message.type === "response" &&
        message.command === "get_state" &&
        message.id === requestId
      ) {
        matchingResponse = message;
        child.stdin.end();
      }
    }
  });

  child.stderr.on("data", (chunk) => {
    if (stderrBuffer.length < 4096) {
      stderrBuffer += chunk;
    }
  });

  child.stdin.write(
    `${JSON.stringify({ id: requestId, type: "get_state" })}\n`,
  );

  const result = await new Promise((resolveResult, rejectResult) => {
    timeoutHandle = setTimeout(() => {
      child.kill("SIGTERM");
      rejectResult(new Error("PI_RPC_SMOKE_TIMEOUT"));
    }, 10000);

    child.once("error", rejectResult);
    child.once("close", (code, signal) => {
      if (!matchingResponse?.success) {
        rejectResult(
          new Error(
            `PI_RPC_GET_STATE_FAILED code=${String(code)} signal=${String(signal)} stderr=${stderrBuffer.trim()}`,
          ),
        );
        return;
      }
      if (code !== 0) {
        rejectResult(
          new Error(
            `PI_RPC_EXIT_FAILED code=${String(code)} signal=${String(signal)} stderr=${stderrBuffer.trim()}`,
          ),
        );
        return;
      }

      resolveResult({
        command: matchingResponse.command,
        correlationMatched: matchingResponse.id === requestId,
        modelConfigured: matchingResponse.data?.model != null,
        noBuiltinTools: true,
        noSession: matchingResponse.data?.sessionFile == null,
        offline: true,
        success: true,
      });
    });
  });

  console.log(JSON.stringify(result));
} finally {
  if (timeoutHandle) {
    clearTimeout(timeoutHandle);
  }
  if (child && child.exitCode == null && child.signalCode == null) {
    child.kill("SIGTERM");
  }
  await rm(configDirectory, { force: true, recursive: true });
}
