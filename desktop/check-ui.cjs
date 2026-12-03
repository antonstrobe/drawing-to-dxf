const { checkModel } = require("./check-step.cjs");
const { _electron } = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");

const [mode, profile, bundleRoot] = process.argv.slice(2);
const root = bundleRoot || path.dirname(__dirname);
const results = path.join(root, "results");
const testFile = (name) => path.join(root, "examples", name);

async function check() {
  await fs.mkdir(results, {recursive:true});
  const instance = await _electron.launch({
    executablePath: path.join(root, "desktop", "node_modules", "electron", "dist", "electron.exe"),
    args: ["--user-data-dir=" + profile, path.join(root, "desktop")],
    cwd: root,
    chromiumSandbox: true,
  });
  const evidence = { checks: [], externalRequests: [] };
  let page;
  try {
    page = await instance.firstWindow();
    page.setDefaultTimeout(30000);
    evidence.electron = await instance.evaluate(() => process.versions.electron);
    assert.ok(evidence.electron);
    page.on("request", (req) => {
      if (/^https?:/.test(req.url()) && new URL(req.url()).origin !== "http://127.0.0.1:8517") {
        evidence.externalRequests.push(new URL(req.url()).origin);
      }
    });
    const button = (name) => page.getByRole("button", { name, exact: true });
    const visible = (text) => page.getByText(text, { exact: false }).first().waitFor();
    const download = button("Скачать DXF");
    const confirm = button("Подтвердить геометрию и размеры");
    const recognize = button("Распознать");
    async function waitForDownload(enabled) {
      // Streamlit retains the prior widget briefly while applying a rerun.
      await page.waitForFunction(wanted => {
        const matches = [...document.querySelectorAll("button")].filter(
          el => el.textContent.trim() === "Скачать DXF" && el.getClientRects().length);
        return matches.length === 1 && !matches[0].disabled === wanted;
      }, enabled);
    }
    const upload = page.locator("input[type=file]");
    const number = (id) => page.getByRole("spinbutton", { name: "Значение №" + id, exact: true });
    async function setNumber(id, value) {
      await number(id).fill(value);
      await number(id).press("Enter");
    }
    async function analyze() {
      const success = page.getByText("Получен ответ Gemma.", { exact: false });
      const failure = page.getByText(/Ответ Ollama не прошёл|Локальная Ollama недоступна/);
      await recognize.click();
      await success.or(failure).first().waitFor({ timeout: 260000 });
      assert.equal(await failure.count(), 0, "Ollama отклонила ответ, см. экран проверки");
    }
    async function checkRow(filled) {
      const row = page.locator(".st-key-source_row");
      for (const width of [750, 900, 1400]) {
        await instance.evaluate(({ BrowserWindow }, w) => BrowserWindow.getAllWindows()[0].setSize(w, 940), width);
        await page.waitForFunction(w => Math.abs(window.outerWidth-w)<4, width);
        await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        const bounds = await row.evaluate((el, hasFile) => {
          const zone = el.querySelector('[data-testid="stFileUploaderDropzone"]');
          const file = hasFile ? zone : zone.querySelector('button');
          const select = el.querySelector('[data-testid="stSelectbox"] [role="group"]');
          const load = el.querySelector('[data-testid="stButton"] button');
          return [file,select,load].map(node => {
            const { x,y,width,height } = node.getBoundingClientRect();
            return {x,y,width,height};
          });
        },filled);
        const [file,select,load] = bounds;
        console.log("Панель",width,filled,JSON.stringify(bounds));
        for (const item of [select,load]) {
          assert.ok(Math.abs(item.y-file.y)<=1 && Math.abs(item.height-file.height)<=1,
                    "Контролы не совпадают по вертикали");
          assert.ok(Math.abs(item.width-file.width)<=1,"Ширина контролов различается");
        }
        const gap1 = select.x-file.x-file.width;
        const gap2 = load.x-select.x-select.width;
        assert.ok(gap1>=8 && Math.abs(gap1-gap2)<=1,"Неодинаковые интервалы");
        (evidence.layout ??= []).push({width,filled,bounds});
      }
      if (!filled) await row.screenshot({path:path.join(results,"source-row.png")});
    }
    await button("Загрузить пример").waitFor();
    if (mode === "install") {
      await page.getByText("✓ Gemma 4 E2B установлена",{exact:true}).waitFor({timeout:240000});
      evidence.checks.push("Установка отсутствующего тега через экран первого запуска");
      await fs.writeFile(path.join(results,"ui-install.json"),JSON.stringify(evidence,null,2),"utf8");
      return;
    }
    await checkRow(false);
    await button("Загрузить пример").click();
    await download.waitFor();
    await waitForDownload(false);
    await page.locator('img[alt="Выбранная область чертежа"]').waitFor();
    if (mode === "offline") {
      await recognize.click();
      await visible("Локальная Ollama недоступна");
      await waitForDownload(false);
      evidence.checks.push("Ollama остановлена, Electron показывает отказ, скачивание отключено");
    } else {
      for (const name of ["plate-120x70", "step-80x50"]) {
        await upload.setInputFiles(testFile(name + ".pdf"));
        await visible("страница 1 · " + name + ".pdf");
        if (name === "plate-120x70") await checkRow(true);
        const start = Date.now();
        await analyze();
        await confirm.waitFor();
        evidence.checks.push(name + ": ответ Gemma за " + ((Date.now()-start)/1000).toFixed(1) + " с");
        if (name === "plate-120x70") {
          await setNumber(1, "0");
          await confirm.click();
          await visible("Нет масштаба.");
          await waitForDownload(false);
          await setNumber(1, "120");
          await setNumber(2, "79");
          await confirm.click();
          await visible("Конфликт размеров.");
          await waitForDownload(false);
          await setNumber(2, "70");
          evidence.checks.push("Нулевая опора и конфликт 79/70 мм заблокировали скачивание");
        }
        await confirm.click();
        await visible("Проверено. Масштаб");
        await waitForDownload(true);
        const output = path.join(profile, name + ".dxf");
        // Тест выбирает временный файл вместо ручного выбора в нативном диалоге.
        // Записываемые байты формирует штатный DownloadItem Electron.
        await instance.evaluate(({ BrowserWindow }, file) => {
          const session = BrowserWindow.getAllWindows()[0].webContents.session;
          session.once("will-download", (_event, item) => {
            if (item.getSaveDialogOptions().title !== "Сохранить DXF") throw Error("Нет диалога сохранения DXF");
            item.setSavePath(file);
            item.once("done", (_e, state) => { globalThis.testDownloadResult = state; });
          });
          globalThis.testDownloadResult = null;
        }, output);
        await download.click();
        let state;
        for (let i=0; i<100 && !state; i++) {
          await new Promise(resolve => setTimeout(resolve, 100));
          state = await instance.evaluate(() => globalThis.testDownloadResult);
        }
        assert.equal(state, "completed", "Electron не завершил скачивание DXF");
        await fs.copyFile(output, path.join(results, name + "-ui.dxf"));
        evidence.checks.push(name + ": скачан DXF из окна Electron");
        const open3d = page.getByRole("link", {name:"Открыть 3D в Cascade Studio"});
        assert.equal(await open3d.count(), 0, "Без толщины модель должна быть недоступна");
        const thickness = page.getByRole("spinbutton", {name:"Толщина детали, мм"});
        await thickness.fill(name === "plate-120x70" ? "8" : "5");
        await thickness.press("Enter");
        const summary = await checkModel(instance,page,name,results,() => open3d.click());
        evidence.checks.push(name + ": " + summary);
        if (name === "plate-120x70") {
          await page.getByRole("heading", { name:"Чертёж",exact:true }).scrollIntoViewIfNeeded();
          await page.screenshot({path:path.join(results,"ui-verified.png")});
        }
      }
      await upload.setInputFiles(path.join(profile,"raster-plate.png"));
      await visible("страница 1 · raster-plate.png");
      await analyze();
      const save = button("Сохранить исправления черновика");
      await number(1).fill("121");
      await save.click();
      assert.equal(Number((await number(1).inputValue()).replace(",",".")),121);
      await waitForDownload(false);
      evidence.checks.push("PNG: подписи распознаны, значение исправлено, экспорт отключён");
      await upload.setInputFiles(testFile("unreadable.png"));
      await visible("страница 1 · unreadable.png");
      await analyze();
      await visible("Получен ответ Gemma. Подписей: 0.");
      await waitForDownload(false);
      evidence.checks.push("Нечитаемый PNG: ноль подписей и запрет экспорта");
    }
    assert.equal(evidence.externalRequests.length, 0);
    await fs.writeFile(path.join(results, "ui-" + mode + ".json"),JSON.stringify(evidence,null,2),"utf8");
    console.log(JSON.stringify(evidence));
  } catch (error) {
    if (page) console.error((await page.locator("body").innerText()).slice(-2300));
    throw error;
  } finally {
    await instance.close();
  }
}
check().catch(error => { console.error(error); process.exitCode = 1; });
