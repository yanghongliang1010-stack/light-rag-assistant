import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../", import.meta.url));
const localPython = `${root}.venv/bin/python`;
const server = spawn(existsSync(localPython) ? localPython : "python", ["scripts/run_browser_test_server.py"], {
  cwd: `${root}backend`, stdio: "inherit",
});
for (const signal of ["SIGTERM", "SIGINT"]) process.on(signal, () => server.kill(signal));
server.on("error", () => { console.error("无法启动公开合成浏览器服务，请检查 Python 环境。"); process.exitCode = 1; });
server.on("exit", code => { process.exitCode = code ?? 1; });
