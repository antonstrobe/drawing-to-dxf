import {makeProjections, makeFlanges, makeSections, inspectSections} from "./projections.js";
import {makeHub,inspectHub} from "./hub.js";
import {makePart, inspectStep} from "./model.js";

const frame = document.querySelector("#studio");
const status = document.querySelector("#status");
const save = document.querySelector("#save");
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const embedded = location.protocol === "http:";
document.body.classList.toggle("embedded",embedded);
const studioPath = embedded ? "../preview_panel.kernel/index.html" : "/studio/index.html";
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
  if (raw.kind==="hub" || raw.kind==="checkedHub") {
    const keys=["pitchRadius","lugRadius","flangeRadius","bore","bolt","foot","neck","baseHeight","height",
                "padHeight","padTop","padBottom","counter","counterDepth"];
    const p=Object.fromEntries(keys.map(k=>[k,raw[k]]));
    if (!keys.every(k=>Number.isFinite(p[k]) && p[k]>=0 && p[k]<5000) ||
        ![p.bore,p.bolt,p.baseHeight].every(positive) ||
        !(p.flangeRadius>p.lugRadius && p.flangeRadius-p.lugRadius<p.pitchRadius &&
          p.bolt<p.lugRadius && p.bore<p.neck && p.neck<p.foot && p.foot<p.flangeRadius &&
          p.bolt+p.foot<p.pitchRadius && p.baseHeight+p.padHeight<p.height &&
          (!p.padHeight || (p.padBottom>=p.padTop && p.padTop>p.bolt && p.padBottom<p.lugRadius)) &&
          (!p.counter || (p.counter>p.bore && p.counter<p.foot && p.counterDepth>0 && p.counterDepth<p.height))))
      throw Error("Несогласованные размеры ступицы и фланца.");
    if (raw.kind==="checkedHub") {
      if (!positive(raw.volume) || !Array.isArray(raw.dims) || raw.dims.length!==3 || !raw.dims.every(positive)) throw Error("Нет проверенных габаритов и объёма.");
      Object.assign(p,{volume:raw.volume,dims:raw.dims});
    }
    return {kind:raw.kind,...p};
  }
  if (raw.kind === "sections" || raw.kind==="reviewed") {
    const box = b => Array.isArray(b) && b.length===6 && b.every(Number.isFinite) && [0,1,2].every(i => b[i]<b[i+3]);
    const boxes = a => Array.isArray(a) && a.length<=64 && a.every(box);
    if (!boxes(raw.adds) || !raw.adds.length || !boxes(raw.cuts) || !positive(raw.height) ||
        !Array.isArray(raw.bores) || raw.bores.length>64 || !raw.bores.every(c=>Array.isArray(c) && c.length===3 && c.every(Number.isFinite) && positive(c[2])))
      throw Error("Некорректные размеры элементов детали.");
    const model={kind:raw.kind,adds:raw.adds,cuts:raw.cuts,bores:raw.bores,height:raw.height};
    if (raw.kind==="reviewed") {
      if (!positive(raw.volume) || !Array.isArray(raw.dims) || raw.dims.length!==3 || !raw.dims.every(positive)) throw Error("Нет проверенных габаритов и объёма.");
      Object.assign(model,{volume:raw.volume,dims:raw.dims});
    }
    return model;
  }
  if (raw.kind === "faces") {
    const ring = r => Array.isArray(r) && r.length>=3 && r.every(point);
    const face = f => f && ring(f.outer) && Array.isArray(f.holes) && f.holes.every(ring) &&
      Array.isArray(f.circles) && f.circles.every(c => Array.isArray(c) && c.length===2 && point(c[0]) && positive(c[1]));
    if (!face(raw.base) || !face(raw.wall) || !positive(raw.base_depth) || !positive(raw.wall_depth))
      throw Error("Некорректная геометрия граней.");
    // Rebuild strictly numeric records before serializing them into CAD code.
    const clean = f => ({outer:f.outer,holes:f.holes,circles:f.circles});
    return {kind:"faces",base:clean(raw.base),wall:clean(raw.wall),base_depth:raw.base_depth,wall_depth:raw.wall_depth};
  }
  if (raw.kind === "views") {
    const keys = Object.keys(raw.profiles || {});
    if (!Array.isArray(raw.size) || raw.size.length!==3 || !raw.size.every(positive) ||
        !keys.includes("front") || !keys.every(k => ["front","top","side"].includes(k)) ||
        !Object.values(raw.profiles).every(rings => Array.isArray(rings) && rings.length &&
          rings.every(ring => Array.isArray(ring) && ring.length>=3 && ring.every(point))))
      throw Error("Некорректные силуэты проекций.");
    return {kind:"views",size:raw.size,profiles:raw.profiles};
  }
  if (!positive(raw.thickness) || !Array.isArray(raw.loops) || !Array.isArray(raw.circles) ||
      !raw.loops.every(loop => Array.isArray(loop) && loop.length >= 3 && loop.every(point)) ||
      !raw.circles.every(c => Array.isArray(c) && c.length === 2 && point(c[0]) && positive(c[1])) ||
      (!raw.loops.length && raw.circles.length !== 1)) throw Error("Некорректный профиль или толщина.");
  return {kind:raw.kind==="draft"?"draft":"solid",loops:raw.loops, circles:raw.circles, thickness:raw.thickness};
}

function showViewport(api, model) {
  const kind=model.kind;
  const doc = frame.contentDocument;
  doc.querySelector("#topnav").style.display = "none";
  const layout = api._app._dockviewApi;
  layout.maximizeGroup(layout.getPanel("cascadeView"));
  const css = doc.createElement("style");
  css.textContent = ".dv-tabs-and-actions-container{display:none!important} #appbody{height:100vh!important}";
  if (embedded) css.textContent += " #guiPanel{display:none!important}";
  doc.head.append(css);
  api.fitCamera();
  const sections=["reviewed","sections"].includes(kind);
  const raisedOnRight=sections && model.adds.length>1 && model.adds[1][0]>model.adds[0][0];
  api.setCameraAngle(["hub","checkedHub"].includes(kind) ? 73 : kind==="faces" ? -40 : raisedOnRight ? 142 : sections ? -38 : 35, 34);
  const env=api._app.viewport.environment;
  env.camera.position.sub(env.controls.target).multiplyScalar(["hub","checkedHub"].includes(kind) ? .94 : 1.13).add(env.controls.target);
  env.controls.update();
  env.viewDirty=true;
  frame.classList.add("ready");
}

async function generate(attempt) {
  const profile = parseProfile();
  const section = ["reviewed","sections"].includes(profile.kind);
  const hub=["hub","checkedHub"].includes(profile.kind);
  const draft = !["solid","reviewed","checkedHub"].includes(profile.kind);
  save.hidden = draft;
  frame.classList.remove("ready");
  frame.src = studioPath + "?pass=" + attempt;
  document.querySelector("#dimensions").textContent = draft ? "" : section || hub ? profile.dims.join(" × ")+" мм" : "Толщина " + profile.thickness + " мм · основание Z = 0";
  const api = await until(() => frame.contentDocument?.URL.endsWith("?pass="+attempt) && frame.contentWindow.CascadeAPI?.isReady() && frame.contentWindow.CascadeAPI);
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
  await invoke(hub ? makeHub : section ? makeSections : profile.kind==="faces" ? makeFlanges : profile.kind==="views" ? makeProjections : makePart, "PART_BUILT");
  if (draft) {
    showViewport(api,profile);
    status.className="draft";
    status.textContent="Предварительная 3D-модель · потяните мышью для вращения";
    return;
  }
  const step = await api.getSTEP();
  if (typeof step !== "string" || !step.startsWith("ISO-10303-21;") || !step.includes("MANIFOLD_SOLID_BREP") ||
      !/SI_UNIT\(\.MILLI\.,\.METRE\.\)/i.test(step.replace(/\s/g,"")))
    throw Error("STEP не содержит твёрдого тела в миллиметрах.");
  status.textContent = "Повторное открытие STEP и проверка геометрии…";
  api._app.engine.loadPrexistingExternalFiles({"part.step":{content:step}});
  const report = await invoke(hub ? inspectHub : section ? inspectSections : inspectStep, "STEP_VERIFIED ");
  const volume = Number(report.slice("STEP_VERIFIED ".length));
  if (!Number.isFinite(volume) || volume <= 0) throw Error("Нет подтверждённого объёма.");
  showViewport(api,profile);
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

async function render() {
  for (let attempt=1; attempt<=2; attempt++) {
    try { await generate(attempt); return; }
    catch (error) {
      if (attempt===2) throw error;
      status.textContent="Повторная сборка в новом сеансе CAD…";
    }
  }
}
render().catch(error => {
  status.textContent = "Ошибка построения. " + error.message;
  status.className = "error";
  console.error(error);
});
