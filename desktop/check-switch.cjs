const {_electron}=require("playwright-core");
const assert=require("node:assert/strict");
const path=require("node:path");

async function main(){
  const [profile,root,first,second]=process.argv.slice(2);
  if (!second) throw Error("Specify a test user profile, application directory and two different drawings.");
  const app=await _electron.launch({executablePath:path.resolve(root,"desktop/node_modules/electron/dist/electron.exe"),
    args:["--user-data-dir="+profile,path.resolve(root,"desktop")],chromiumSandbox:true});
  try {
    const page=await app.firstWindow();
    const seen=new Map();
    for(const file of [first,second,first]){
      const previous=await page.locator('iframe[title="Вращаемая 3D-модель детали"]').getAttribute("src",{timeout:500}).catch(()=>null);
      await page.locator("input[type=file]").setInputFiles(file);
      await page.getByText("страница 1 · "+path.basename(file),{exact:false}).first().waitFor();
      await page.waitForFunction(old=>{
        const src=document.querySelector('iframe[title="Вращаемая 3D-модель детали"]')?.getAttribute("src");
        return src && src!==old;
      },previous,{timeout:120000});
      const success=page.getByText("Получен ответ Gemma.",{exact:false}).first();
      const error=page.getByText(/Cached ForwardMsg MISS|Connection error|Ответ Ollama не прошёл/).first();
      await success.or(error).first().waitFor({timeout:260000});
      assert.equal(await error.count(),0,"Ошибка передачи данных или распознавания");
      const frame=page.frameLocator('iframe[title="Вращаемая 3D-модель детали"]');
      await frame.locator("#status.draft").waitFor({timeout:120000});
      const hash=await frame.locator("body").evaluate(()=>location.hash);
      const model=JSON.parse(Buffer.from(hash.slice(1),"base64url").toString("utf8"));
      if(seen.has(file)) assert.equal(hash,seen.get(file),"При повторной загрузке изменилась геометрия");
      seen.set(file,hash);
      console.log(path.basename(file),model.kind,model.bores?.length, "3D готова");
    }
    assert.equal(new Set(seen.values()).size,2,"У разных файлов одна сцена");
  } finally {await app.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
