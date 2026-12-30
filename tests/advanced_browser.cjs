/* Exercise Studio from the packaged directory. No Home Assistant or controller. */
const assert=require("node:assert/strict");
const {spawn}=require("node:child_process");
const {createInterface}=require("node:readline");
const {chromium}=require("playwright-core");
const {resolve}=require("node:path");

async function check(browser,url,width){
  const page=await browser.newPage({viewport:{width,height:880},acceptDownloads:true});
  const errors=[];
  page.on("pageerror",error=>errors.push(String(error)));
  await page.goto(url);
  const completed=async()=>page.getByText(/^Trial complete/).waitFor({timeout:60000});
  await completed();
  assert.match(await page.locator("#summary").innerText(),/76 blocks/);
  assert.equal(await page.locator("#chart polyline").count(),4);
  assert.equal(await page.locator("#items .item").count(),60);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
  await page.locator("#search").fill("L1Out1");
  await page.getByLabel("L1Out1",{exact:true}).fill("57");
  assert.ok(await page.locator("#csv").isDisabled());
  await page.getByText("Code",{exact:true}).click();
  const code=page.locator("#code");
  const source=await code.inputValue();
  assert.equal(JSON.parse(source).settings.L1Out1.value,57);
  await code.fill('{"schema":3,"name":"Broken"}');
  await page.locator("#run").click();
  await page.locator("#run:enabled").waitFor();
  assert.equal(await page.locator("#status").getAttribute("data-kind"),"warn");
  await code.fill(source);
  await page.locator("#seconds").selectOption("60");
  await page.locator("#run").click();
  await completed();
  await page.getByText("Blocks",{exact:true}).click();
  assert.equal(await page.locator("#items .item").count(),76);
  await page.getByText("Registers",{exact:true}).click();
  assert.ok(await page.locator("#items .item").count()>100);
  for(const [name,filename] of [["csv","Ouflex-trial.csv"],["save","Ouflex-design.json"]]){
    const [download]=await Promise.all([page.waitForEvent("download"),page.locator("#"+name).click()]);
    assert.equal(download.suggestedFilename(),filename);
  }
  assert.deepEqual(errors,[]);
  await page.close();
}
async function run(){
  const proc=spawn(process.env.PYTHON||"python3",["-B","tools/advanced/workbench.py","--no-browser"],
                   {cwd:resolve(process.argv[2]),stdio:["ignore","pipe","inherit"]});
  let browser;
  try{
    const lines=createInterface({input:proc.stdout});
    let url;
    for await(const line of lines) if(line.startsWith("http://127.0.0.1:")){url=line;break}
    assert.ok(url);
    browser=await chromium.launch({channel:"chrome",headless:true});
    for(const width of [390,1280])await check(browser,url,width);
    console.log("Ouflex Studio mobile and desktop trials, validation, map and exports passed");
  }finally{proc.kill();if(browser)await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
