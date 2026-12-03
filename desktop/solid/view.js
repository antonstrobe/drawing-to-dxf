import {makePart, inspectStep} from "./model.js";

const frame = document.querySelector("#studio");
const status = document.querySelector("#status");
const save = document.querySelector("#save");
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function until(read, timeout = 90000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    const value = read();
    if (value) return value;
    await sleep(100);
  }
  throw Error("Истекло время ожидания CAD-ядра.");
}

function parseProfile() {
  const raw = JSON.parse(atob(location.hash.slice(1).replace(/-/g,"+").replace(/_/g,"/")));
  const point = a => Array.isArray(a) && a.length === 2 && a.every(Number.isFinite);
  const positive = n => Number.isFinite(n) && n > 0;
  if (!positive(raw.thickness) || !Array.isArray(raw.loops) || !Array.isArray(raw.circles) ||
      !raw.loops.every(loop => Array.isArray(loop) && loop.length >= 3 && loop.every(point)) ||
      !raw.circles.every(c => Array.isArray(c) && c.length === 2 && point(c[0]) && positive(c[1])) ||
      (!raw.loops.length && raw.circles.length !== 1)) throw Error("Некорректный профиль или толщина.");
  return {loops:raw.loops, circles:raw.circles, thickness:raw.thickness};
}

async function generate() {
  const profile = parseProfile();
  document.querySelector("#dimensions").textContent = "Толщина " + profile.thickness + " мм · основание Z = 0";
  const api = await until(() => frame.contentWindow.CascadeAPI?.isReady() && frame.contentWindow.CascadeAPI);
  api.getQuickStart();
  await until(() => !api.isWorking() && api.getConsoleLog().some(line => line.includes("Generation Complete")));
  const invoke = async (fn, marker) => {
    const code = "(" + fn.toString() + ")(" + JSON.stringify(profile) + ");";
    const result = await api.runCode(code);
    if (!result.success || result.errors.length) throw Error(result.errors.join(" "));
    return until(() => {
      const errors = api.getErrors();
      if (errors.length) throw Error(errors.join(" "));
      return api.getConsoleLog().find(line => line.startsWith(marker));
    }, 30000);
  };
  status.textContent = "Построение тела по проверенному профилю…";
  await invoke(makePart, "PART_BUILT");
  const step = await api.getSTEP();
  if (typeof step !== "string" || !step.startsWith("ISO-10303-21;") || !step.includes("MANIFOLD_SOLID_BREP") ||
      !/SI_UNIT\(\.MILLI\.,\.METRE\.\)/i.test(step.replace(/\s/g,"")))
    throw Error("STEP не содержит твёрдого тела в миллиметрах.");
  status.textContent = "Повторное открытие STEP и проверка геометрии…";
  api._app.engine.loadPrexistingExternalFiles({"part.step":{content:step}});
  const report = await invoke(inspectStep, "STEP_VERIFIED ");
  const volume = Number(report.slice("STEP_VERIFIED ".length));
  if (!Number.isFinite(volume) || volume <= 0) throw Error("Нет подтверждённого объёма.");
  const doc = frame.contentDocument;
  doc.querySelector("#topnav").style.display = "none";
  const layout = api._app._dockviewApi;
  layout.maximizeGroup(layout.getPanel("cascadeView"));
  const css = doc.createElement("style");
  css.textContent = ".dv-tabs-and-actions-container{display:none!important} #appbody{height:100vh!important}";
  doc.head.append(css);
  api.fitCamera();
  api.setCameraAngle(35, 28);
  frame.classList.add("ready");
  status.textContent = "✓ STEP проверен · 1 твёрдое тело · " + volume.toLocaleString("ru-RU",{maximumFractionDigits:3}) + " мм³";
  status.className = "ready";
  const url = URL.createObjectURL(new Blob([step], {type:"application/step"}));
  window.addEventListener("pagehide", () => URL.revokeObjectURL(url), {once:true});
  save.onclick = () => {
    const link = document.createElement("a");
    link.href = url; link.download = "part.step"; link.click();
  };
  save.disabled = false;
}

generate().catch(error => {
  status.textContent = "Ошибка построения. " + error.message;
  status.className = "error";
  console.error(error);
});
