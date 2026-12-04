const { app, BrowserWindow, Menu, nativeTheme, session, shell, protocol } = require("electron");
const path = require("node:path");

const { openModel } = require("./studio.cjs");
protocol.registerSchemesAsPrivileged([{scheme:"cadstudio", privileges:{
  standard:true, secure:true, supportFetchAPI:true, corsEnabled:true,
}}]);

const origin = "http://127.0.0.1:8517";
const profile = app.commandLine.getSwitchValue("user-data-dir");
if (profile) app.setPath("userData", profile);
app.commandLine.appendSwitch("lang", "ru");
app.commandLine.appendSwitch("disable-background-networking");
app.setName("Чертёж в DXF");

function allowedURL(address) {
  try {
    const url = new URL(address);
    return url.origin === origin || url.origin === "ws://127.0.0.1:8517" ||
      url.protocol === "data:" || url.protocol === "blob:" && url.origin === origin;
  } catch {
    return false;
  }
}

app.whenReady().then(async () => {
  nativeTheme.themeSource = "dark";
  Menu.setApplicationMenu(null);
  const local = session.fromPartition("drawing");
  local.webRequest.onBeforeRequest((request, done) => done({ cancel: !allowedURL(request.url) }));
  local.setPermissionRequestHandler((_contents, _permission, answer) => answer(false));
  local.on("will-download", (_event, item) => {
    const step = item.getFilename() === "part.step" && item.getURL().startsWith("blob:" + origin + "/");
    if (!allowedURL(item.getURL()) || (!step && !item.getFilename().toLowerCase().endsWith(".dxf"))) {
      item.cancel();
      return;
    }
    item.setSaveDialogOptions({
      title: step ? "Сохранить STEP" : "Сохранить DXF",
      defaultPath: path.join(app.getPath("downloads"), path.basename(item.getFilename())),
      filters: step ? [{name:"Твёрдое тело STEP",extensions:["step","stp"]}] : [{ name: "Чертёж DXF", extensions: ["dxf"] }],
    });
  });
  const window = new BrowserWindow({
    title: "Чертёж → DXF",
    width: 1400, height: 940, minWidth: 750, minHeight: 550,
    backgroundColor: "#11171d",
    webPreferences: { session: local, nodeIntegration: false, contextIsolation: true, sandbox: true },
  });
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith(origin + "/cascade#")) {
      const hash = new URL(url).hash;
      if (hash.length < 1500001 && /^#[A-Za-z0-9_-]+$/.test(hash)) openModel(window, hash);
    }
    if (url === "https://ollama.com/library/gemma4:e2b") shell.openExternal(url);
    return { action: "deny" };
  });
  window.webContents.on("will-navigate", (event, url) => {
    if (new URL(url).origin !== origin) event.preventDefault();
  });
  let closing = false;
  window.on("close", () => { closing = true; });
  try {
    await window.loadURL(origin);
  } catch (error) {
    if (!closing) throw error;
  }
}).catch((error) => {
  console.error(error.message);
  app.exit(1);
});

app.on("window-all-closed", () => app.quit());
