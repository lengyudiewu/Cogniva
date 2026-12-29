// Codex installs plugins globally. Forward only events in the approved project.
import { execFileSync, spawn } from "node:child_process";
import { readFileSync, realpathSync } from "node:fs";
import { isAbsolute, join, relative, sep } from "node:path";

const file = __COGNIVA_CONFIG_JSON__;
const mcp = process.argv[2] === "mcp";

function inside(root, cwd) {
  const path = relative(realpathSync(root), realpathSync(cwd));
  return !isAbsolute(path) && path !== ".." && !path.startsWith(".." + sep);
}

async function run() {
  const { enabled, server, roots, connector, state } = JSON.parse(readFileSync(file, "utf8"));
  if (!enabled) return;
  const all = roots.length === 1 && roots[0] === "*";
  // MCP runs from the plugin directory and has no reliable project cwd.
  if (mcp && !all) return;
  let input = "";
  if (!mcp) {
    for await (const chunk of process.stdin.setEncoding("utf8")) input += chunk;
    const { cwd } = JSON.parse(input);
    if (!all && (!cwd || !isAbsolute(cwd) || !roots.some(root => inside(root, cwd)))) return;
  }
  const token = execFileSync(connector, ["--memory-token"], {
    windowsHide: true, encoding: "utf8", timeout: 5000, stdio: ["ignore", "pipe", "ignore"]
  }).trim();
  if (!/^[a-f0-9]{64}$/.test(token)) return;
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(OPENVIKING_|OV_)/i.test(k)));

  const url = server.replace(/\/$/, "") + "/api/desktop/memory";
  Object.assign(env, {
    OPENVIKING_HOOK_SOURCE: "codex", OPENVIKING_CREDENTIAL_SOURCE: "env",
    OPENVIKING_URL: url, OPENVIKING_MCP_URL: url + "/mcp", OPENVIKING_API_KEY: token,
    OPENVIKING_ACCOUNT: "cogniva", OPENVIKING_USER: "archive",
    OPENVIKING_HOME: state, OPENVIKING_CODEX_STATE_DIR: join(state, "codex"),
    OPENVIKING_PENDING_DIR: join(state, "pending"), OPENVIKING_HOOK_STATE_DIR: join(state, "hooks"),
    OPENVIKING_RECALL_PEER_SCOPE: all ? "all" : "actor",
    OPENVIKING_RECALL_COMPRESS: "off", OPENVIKING_USAGE_VIEW: "off"
  });
  const entry = join(import.meta.dirname, mcp ? "servers/mcp-proxy.mjs" : "scripts/hook.mjs");
  const child = spawn(process.execPath, [entry, ...process.argv.slice(2)], {
    env, windowsHide: true, stdio: [mcp ? "inherit" : "pipe", "inherit", "inherit"]
  });
  if (!mcp) child.stdin.end(input);
  child.on("exit", code => { process.exitCode = code ?? 1; });
}

run().catch(() => { process.exitCode = mcp ? 1 : 0; });
