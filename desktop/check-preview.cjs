const {_electron} = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");

async function main() {
  const [file, profile, bundleRoot, reference] = process.argv.slice(2);
  const root = bundleRoot || path.dirname(__dirname);
  const app = await _electron.launch({executablePath:path.join(root,"desktop/node_modules/electron/dist/electron.exe"),
    args:["--user-data-dir="+profile,path.join(root,"desktop")],chromiumSandbox:true});
  const logs=[];
  try {
    const page=await app.firstWindow();
    page.on("pageerror",err=>logs.push(err.message));
    page.on("requestfailed",req=>logs.push(req.url().split("#")[0]+": "+req.failure()?.errorText));
    page.on("console",m=>{ if (m.type()==="error") logs.push(m.text().slice(0,200)); });
    const upload=page.locator("input[type=file]");
    await upload.setInputFiles(file);
    const viewer=page.frameLocator('iframe[title="Вращаемая 3D-модель детали"]');
    await viewer.locator("#status.draft, #status.error").first().waitFor({timeout:125000});
    const message=await viewer.locator("#status").innerText();
    assert.match(message,/Предварительная 3D-модель/);
    const img=page.locator('img[alt="Выбранная область чертежа"]').first();
    const [drawing,panel]=await Promise.all([img.boundingBox(),page.locator('iframe[title="Вращаемая 3D-модель детали"]').boundingBox()]);
    assert.ok(panel.x>=drawing.x+drawing.width-2 && panel.height>300,"Панель не справа от чертежа");
    const inner=viewer.frameLocator("#studio");
    const screenshot=await inner.locator("body").evaluate(()=>window.CascadeAPI.screenshot());
    await fs.writeFile(path.join(profile,"model.png"),Buffer.from(screenshot.split(",")[1],"base64"));
    await page.screenshot({path:path.join(profile,"workspace.png")});
    const info=await page.locator(".st-key-drawing_workspace").innerText();
    console.log(JSON.stringify({message,info:info.slice(-900),drawing,panel}));
    if (reference) {
      const ref=JSON.parse(await fs.readFile(reference,"utf8"));
      const hub=ref.kind==="hub";
      const review=page.getByText(hub?"Уточнить размеры подпятника для STEP":"Уточнить размеры для STEP",{exact:true});
      await review.waitFor({timeout:260000});
      await review.click();
      const entry=async(label,value)=>{
        const field=page.getByRole("spinbutton",{name:label,exact:true});
        await field.fill(String(value)); await field.press("Enter");
      };
      if (hub) {
        await entry("Габарит фланца по X, мм",ref.width);
        await entry("Общая высота по Z, мм",ref.height*1.25);
        await page.getByText("Конфликт масштаба.",{exact:false}).first().waitFor();
        await entry("Общая высота по Z, мм",ref.height);
        for (const [label,value] of Object.entries(ref.fields)) {
          const box=page.getByRole("textbox",{name:label,exact:true});
          await box.fill(value); await box.press("Enter");
          await page.waitForTimeout(300);
        }
        await page.locator("label").filter({hasText:"Подтверждаю номинальные размеры и упрощения подпятника"}).first().click();
      } else {
        await entry("Габарит по X, мм",ref.width);
        await entry("Контрольный габарит по Y, мм",ref.depth*1.25);
        await page.getByText("Конфликт масштаба.",{exact:false}).first().waitFor();
        await entry("Контрольный габарит по Y, мм",ref.depth);
        for(const [label,rows] of [["Материал (",ref.adds],["Выборки (",ref.cuts],["Сквозные отверстия (",ref.bores]]) {
          const input=page.getByRole("textbox",{name:new RegExp("^"+label.slice(0,-2))});
          await input.fill(rows.map(row=>row.join(" ")).join("\n"));
          await input.press("Control+Enter");
          await page.waitForTimeout(800);
          assert.equal(await input.inputValue(),rows.map(row=>row.join(" ")).join("\n"));
        }
        await page.locator("label").filter({hasText:"Подтверждаю все элементы и их размеры по чертежу"}).first().click();
      }
      await viewer.locator("#status.ready,#status.error").waitFor({timeout:150000});
      const verified=await viewer.locator("#status").innerText();
      assert.match(verified,/STEP проверен/);
      const output=path.join(profile,"reviewed.step");
      await app.evaluate(({session},file)=>{
        session.fromPartition("drawing").once("will-download",(_,item)=>item.setSavePath(file));
      },output);
      await viewer.getByRole("button",{name:"Сохранить STEP"}).click();
      await page.waitForTimeout(600);
      assert.match(await fs.readFile(output,"ascii"),/END-ISO-10303-21;/);
      await fs.copyFile(output,path.join(profile,"part-checked.step"));
      console.log(verified);
      const shot=await inner.locator("body").evaluate(()=>window.CascadeAPI.screenshot());
      await fs.writeFile(path.join(profile,"reviewed.png"),Buffer.from(shot.split(",")[1],"base64"));
    }
    await upload.setInputFiles(path.join(root,"examples/unreadable.png"));
    await page.getByText("Устойчивый профиль не найден.",{exact:false}).first().waitFor({timeout:90000});
    assert.equal(await page.locator('iframe[title="Вращаемая 3D-модель детали"]').count(),0);
    console.log("Прежняя модель снята при смене файла.");
  } catch(error) {
    const page=app.windows()[0];
    if(page) console.error("inputs:",await page.locator("textarea").evaluateAll(els=>els.map(e=>[e.getAttribute("aria-label"),e.value])),"frames:",page.frames().map(f=>f.url().split("#")[0]),(await page.locator("body").innerText()).slice(0,2500));
    console.error(logs.slice(-18)); throw error;
  } finally {await app.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
