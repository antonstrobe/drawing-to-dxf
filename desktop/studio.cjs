const { BrowserWindow, app, net, session } = require("electron");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const scheme = "cadstudio";
const base = "cadstudio://local";
const vendor = path.resolve(__dirname, "../runtime/cascade");
const shell = path.join(__dirname, "solid");
let studioSession;
let modelWindow;

function getSession() {
  if (studioSession) return studioSession;
  studioSession = session.fromPartition("cad-studio");
  studioSession.setPermissionRequestHandler((_contents, _permission, reply) => reply(false));
  studioSession.webRequest.onBeforeRequest((request, done) => {
    done({ cancel: ![base + "/", "blob:" + base + "/", "data:"].some(prefix => request.url.startsWith(prefix)) });
  });
  studioSession.protocol.handle(scheme, async ({url}) => {
    const target = new URL(url);
    if (target.host !== "local") return new Response(null, {status: 404});
    const pathname = decodeURIComponent(target.pathname);
    const isStudio = pathname.startsWith("/studio/");
    const root = isStudio ? vendor : shell;
    let relative = pathname.slice(isStudio ? 8 : 1);
    // The upstream worker requests three fonts. All text here uses bundled Roboto.
    if (isStudio && ["fonts/Papyrus.ttf", "fonts/Consolas.ttf"].includes(relative)) relative = "fonts/Roboto.ttf";
    if (!/^[\w./-]+$/.test(relative) || relative.split("/").includes("..")) return new Response(null, {status: 404});
    const file = path.resolve(root, relative);
    if (!file.startsWith(root + path.sep)) return new Response(null, {status: 404});
    try {
      const response = await net.fetch(pathToFileURL(file).href);
      const mime = {".js":"text/javascript", ".html":"text/html; charset=utf-8", ".css":"text/css", ".wasm":"application/wasm"};
      const type = mime[path.extname(file)] || response.headers.get("content-type") || "application/octet-stream";
      return new Response(response.body, {status: response.status, headers: {"Content-Type": type}});
    } catch { return new Response(null, {status: 404}); }
  });
  studioSession.on("will-download", (event, item, contents) => {
    if (contents !== modelWindow?.webContents || !item.getURL().startsWith("blob:" + base + "/") ||
        item.getFilename() !== "part.step") { event.preventDefault(); return; }
    item.setSaveDialogOptions({title:"Сохранить STEP", defaultPath:path.join(app.getPath("downloads"), "part.step"),
      filters:[{name:"Твёрдое тело STEP", extensions:["step","stp"]}]});
  });
  return studioSession;
}

function openModel(parent, hash) {
  if (modelWindow && !modelWindow.isDestroyed()) modelWindow.destroy();
  const window = new BrowserWindow({parent, title:"Cascade Studio · Модель STEP", width:1150, height:800,
    minWidth:640, minHeight:480, backgroundColor:"#111820",
    webPreferences:{session:getSession(), nodeIntegration:false, contextIsolation:true, sandbox:true}});
  modelWindow = window;
  window.webContents.setWindowOpenHandler(() => ({ action:"deny" }));
  window.webContents.on("will-navigate", event => event.preventDefault());
  window.on("closed", () => { if (modelWindow === window) modelWindow = null; });
  window.loadURL(base + "/view.html" + hash).catch(error => {
    if (!window.isDestroyed()) console.error("Cascade Studio:", error.message);
  });
}
module.exports = {openModel};
