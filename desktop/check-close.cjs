const assert = require("node:assert/strict");
const http = require("node:http");
const { once } = require("node:events");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { spawn, execFile } = require("node:child_process");
const { promisify } = require("node:util");
const run = promisify(execFile);

async function checkClose() {
  const desktop = process.argv[2] || __dirname;
  const server = http.createServer();
  const request = once(server, "request");
  server.listen(8517, "127.0.0.1");
  await once(server, "listening");
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), "drawing-close-"));
  let child;
  let timer;
  try {
    const env = {...process.env};
    delete env.ELECTRON_RUN_AS_NODE;
    child = spawn(path.join(desktop, "node_modules", "electron", "dist", "electron.exe"),
      ["--user-data-dir=" + profile, desktop], { env, stdio: "inherit" });
    const exited = once(child, "exit");
    const deadline = new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error("Electron close timed out")), 30000);
    });
    await Promise.race([request, deadline]);
    // Close only our child while its first HTTP response is intentionally pending.
    await run("powershell.exe", ["-NoProfile", "-Command",
      "if (!(Get-Process -Id " + child.pid + ").CloseMainWindow()) { exit 1 }"],
      {windowsHide: true});
    const [exitCode] = await Promise.race([exited, deadline]);
    assert.equal(exitCode, 0);
    console.log("Electron closed before the first page loaded, exit code 0.");
  } finally {
    clearTimeout(timer);
    if (child && child.exitCode === null && child.signalCode === null) child.kill();
    server.closeAllConnections();
    server.close();
    const target = path.resolve(profile);
    if (path.dirname(target) !== path.resolve(os.tmpdir()) || !path.basename(target).startsWith("drawing-close-")) {
      throw new Error("Unexpected test profile path");
    }
    await fs.rm(target, {recursive: true, force: true, maxRetries: 5});
  }
}

checkClose().catch(error => { console.error(error); process.exitCode = 1; });
