// Exercise alternate CAD topologies without running recognition.
const http = require("node:http");
const {once} = require("node:events");
const path = require("node:path");
const fs = require("node:fs/promises");
const {_electron} = require("playwright-core");
const {checkModel} = require("./check-step.cjs");

async function main() {
  const output = path.resolve(process.argv[2]);
  const desktop = process.argv[3] ? path.resolve(process.argv[3]) : __dirname;
  await fs.mkdir(output,{recursive:true});
  const server = http.createServer((_req,res) => {
    res.writeHead(200,{"content-type":"text/html"});
    res.end('<!doctype html><title>CAD profile test</title><a target="_blank">Open CAD</a>');
  });
  server.listen(8517,"127.0.0.1");
  await once(server,"listening");
  let instance;
  try {
    instance = await _electron.launch({executablePath:path.join(desktop,"node_modules/electron/dist/electron.exe"),
      args:["--user-data-dir="+path.join(output,"profile"),desktop],chromiumSandbox:true});
    const page = await instance.firstWindow();
    const cases = [
      ["disc",{loops:[],circles:[[[7,7],7]],thickness:3}],
      ["cutout",{loops:[[[0,0],[40,0],[40,30],[0,30]],[[8,7],[14,7],[14,15],[8,15]]],circles:[],thickness:4}],
    ];
    for (const [name,profile] of cases) {
      const href="http://127.0.0.1:8517/cascade#"+Buffer.from(JSON.stringify(profile)).toString("base64url");
      await page.locator("a").evaluate((a,url) => a.href=url,href);
      await checkModel(instance,page,name,output,() => page.locator("a").click());
    }
  } finally {
    if (instance) await instance.close();
    server.closeAllConnections(); server.close();
  }
}
main().catch(error => { console.error(error); process.exitCode=1; });
