const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs/promises");

async function checkModel(instance, page, name, results, open) {
  const opening = instance.waitForEvent("window", {timeout:30000});
  await open();
  const view = await opening;
  const logs = [];
  view.on("pageerror", e => logs.push(e.message));
  view.on("console", m => logs.push(m.text().slice(0,340)));
  view.on("requestfailed", req => logs.push("Failed: " + req.url().split("#")[0]));
  try {
    await view.waitForFunction(() => document.querySelector("#status")?.className, null, {timeout:160000});
    const message = await view.locator("#status").innerText();
    assert.match(message, /STEP проверен/, message);
    const target = path.join(results,name + ".step");
    await instance.evaluate(({session}, file) => {
      globalThis.stepState = "";
      session.fromPartition("cad-studio").once("will-download", (_,item) => {
        if(item.getSaveDialogOptions().title !== "Сохранить STEP") throw Error("Нет диалога STEP");
        item.setSavePath(file);
        item.once("done", (_e,state) => {globalThis.stepState = state;});
      });
    }, target);
    await view.getByRole("button",{name:"Сохранить STEP"}).click();
    for(let i=0;i<100 && !await instance.evaluate(() => globalThis.stepState);i++)
      await new Promise(resolve => setTimeout(resolve,100));
    assert.equal(await instance.evaluate(() => globalThis.stepState), "completed");
    assert.match(await fs.readFile(target,"ascii"),/MANIFOLD_SOLID_BREP/);
    const canvas = await view.evaluate(() => {
      const canvas = document.querySelector("#studio").contentWindow.CascadeAPI._app.viewport.environment.curCanvas;
      const {width,height} = canvas.getBoundingClientRect();
      return {width,height};
    });
    assert.ok(canvas && canvas.width > 200 && canvas.height > 200);
    const image = await view.evaluate(() => document.querySelector("#studio").contentWindow.CascadeAPI.screenshot());
    await fs.writeFile(path.join(results,name+"-3d.png"),Buffer.from(image.split(",")[1],"base64"));
    console.log(name, message);
    return message;
  } catch (error) {
    console.error(await view.locator("#status").innerText(), logs.slice(-25));
    throw error;
  } finally { await view.close(); }
}
module.exports = {checkModel};
