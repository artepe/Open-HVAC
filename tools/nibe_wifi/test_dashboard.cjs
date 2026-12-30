// Optional browser test. The server uses a temporary home, loopback and the S1255 simulator.
const {chromium} = require("playwright-core");
const {spawn} = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {once} = require("node:events");
const {createInterface} = require("node:readline");

async function test(){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),"nibe-dashboard-"));
  const root=path.resolve(process.argv[2]||__dirname);
  const server=spawn(process.env.PYTHON||"python3",["-B","-u","server.py","--app"],{
    cwd:root,env:{...process.env,HOME:home,PYTHONNOUSERSITE:"1"},stdio:["pipe","pipe","inherit"]});
  const stopped=once(server,"exit");
  const lines=createInterface({input:server.stdout});
  let browser;
  try{
    const first=await Promise.race([once(lines,"line"),stopped]);
    if(typeof first[0]!=="string"||!first[0].startsWith("http://127.0.0.1:"))throw Error("No local server");
    const origin=new URL(first[0]).origin;
    browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
    const page=await browser.newPage({viewport:{width:1280,height:800}});
    page.setDefaultTimeout(5000);
    const problems=[];
    page.on("pageerror",error=>problems.push(error.message));
    let fail=true;
    await page.route("**/*",route=>{
      const req=route.request(),url=new URL(req.url());
      if(url.origin!==origin||req.method()==="POST"&&!["/api/state","/api/cloud/status"].includes(url.pathname)){
        problems.push("Unexpected request outside the demo");
        return route.abort();
      }
      if(url.pathname==="/api/state"&&fail)return route.abort();
      return route.continue();
    });
    await page.goto(first[0]);
    const retry=page.locator("#retry");
    await retry.waitFor();
    assert.equal(await page.locator(".workspace").isVisible(),false);
    fail=false;
    await retry.click();
    await page.locator("#overview").waitFor();
    assert.match(await page.locator("#context").textContent(),/S1255\s*Demo/);
    assert.ok(await page.locator("#metrics .metric").count()>0);
    const menu=page.locator("nav [data-go]");
    for(const width of [1280,760,390]){
      await page.setViewportSize({width,height:800});
      for(const section of ["overview","settings","registers","journal","connect"]){
        await menu.and(page.locator('[data-go="'+section+'"]')).click();
        await page.locator("#"+section).waitFor();
        assert.equal(await page.locator("nav [aria-current=page]").count(),1);
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false,section+" overflows at "+width);
      }
    }
    await menu.and(page.locator('[data-go="registers"]')).click();
    await page.keyboard.press("Control+f");
    const filter=page.locator("#filter");
    assert.ok(await filter.evaluate(el=>document.activeElement===el));
    await filter.fill("no-such-register");
    assert.ok(await page.locator("#export").isDisabled());
    await page.locator("[data-clear-search]").click();
    assert.ok(await page.locator("#export").isEnabled());
    await filter.fill("26");
    assert.ok(await page.locator("#results button[data-read='26']").count()>0);
    fail=true;
    await page.locator("#warning").waitFor();
    assert.equal(await page.locator("#results button[data-read]:enabled").count(),0);
    fail=false;
    await page.locator("#warning").waitFor({state:"hidden"});
    assert.equal(await filter.inputValue(),"26");
    assert.ok(await page.locator("#results button[data-read]:enabled").count()>0);
    assert.deepEqual(problems,[]);
    console.log("Dashboard startup recovery, navigation, search and disconnect checks passed");
  }finally{
    lines.close();
    server.stdin.end();
    if(browser)await browser.close();
    await stopped;
    fs.rmSync(home,{recursive:true,force:true});
  }
}
test().catch(error=>{
  console.error(error.message.replace(/#[\w-]{30,}/g,"#[redacted]"));
  process.exitCode=1;
});
