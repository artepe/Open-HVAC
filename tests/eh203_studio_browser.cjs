// Run with Node, playwright-core and a built Studio bundle. Start a private test service.
// No existing service URL is accepted. Never select a real serial port.
const {chromium, webkit} = require("playwright-core");
const {spawn} = require("node:child_process");
const assert = require("node:assert/strict");
const {once} = require("node:events");
const {createInterface} = require("node:readline");
const {mkdtempSync, rmSync, existsSync} = require("node:fs");
const {tmpdir} = require("node:os");
const {join, resolve} = require("node:path");

async function test() {
  const bundle = process.argv[2];
  assert.ok(bundle?.endsWith(".app"), "Pass the path to the built Studio.app");
  const res = resolve(bundle, "Contents/Resources");
  const runtime = join(res,"Python/bin/python3.12");
  assert.ok(existsSync(runtime));
  const folder = mkdtempSync(join(tmpdir(),"studio-demo-"));
  const child = spawn(runtime, ["-I","-B",join(res,"Service/launch.py"),"--no-browser","--watch-parent"],
    {env:{...process.env,OPENHVAC_DATA:folder},stdio:["pipe","pipe","inherit"]});
  const exit = once(child, "exit");
  let browser;
  try {
    const [line] = await Promise.race([once(createInterface({input:child.stdout}), "line"),
      exit.then(()=>{throw Error("Studio exited before startup");})]);
    const url = line.match(/^Open HVAC Service Pro: (http:\/\/127\.0\.0\.1:\d+\/)$/)?.[1];
    assert.ok(url);
    browser = await (process.argv.includes("--webkit") ? webkit.launch() : chromium.launch({channel:"chrome"}));
    const context = await browser.newContext({locale:"fi-FI",viewport:{width:1030,height:705}});
    const errors = [], changes = [], ports = [{device:"/dev/cu.usbserial-FIXTURE",description:"Offline only"}];
    const page = await context.newPage();
    page.setDefaultTimeout(7500);
    page.on("pageerror",err=>errors.push(err.message));
    await context.route("**/api/eh203/*", async route=>{
      const action = route.request().url().split("/").pop();
      if(action === "ports") return route.fulfill({json:{ports}});
      if(action === "start"){errors.push("Unexpected connection request");return route.abort();}
      if(action === "write" || action === "undo") changes.push(route.request().postDataJSON());
      await route.continue();
    });
    const click = selector=>page.locator(selector).click();
    const nav = i=>click(`#tabs [data-tab="${i}"]`);
    const lcd = ()=>page.locator(".lcd .chars").innerText();
    const apply = async()=>{
      assert.equal(await page.locator("#save").innerText(),"Vahvista harjoitus");
      await click("#save");
      await page.locator("#edit").waitFor({state:"hidden"});
      await page.locator("#notice:not(.bad)").waitFor();
      await click("#notice button");
    };
    await page.goto(url+"eh203");
    await page.locator(".lcd .chars").waitFor();
    assert.equal(await page.locator("#link").innerText(),"Harjoitustila");
    assert.equal(await page.locator("#tabs button").count(),8);
    assert.equal(await page.locator(".ln").count(),4);
    await click("#e3Cable");
    await page.locator("#e3Connect:enabled").waitFor();
    assert.equal(await page.locator("#e3Writes").isChecked(),false);
    await page.keyboard.press("Escape");
    await click("[data-cmd=group]");
    assert.match(await lcd(),/^L2 /);
    await page.keyboard.press("g");
    assert.match(await lcd(),/^LV /);
    await click("[data-choose='0']");
    await click("[data-cmd=plus]");
    assert.match(await lcd(),/^Mittaukset/);
    await page.keyboard.press("Escape");
    for (const key of ["Enter","Enter","Enter","ArrowRight","Enter"]) await page.keyboard.press(key);
    assert.match(await page.locator(".review").innerText(),/21,5 °C → 22,0 °C/);
    await click("#cancel");
    assert.equal(changes.length,0);
    await click(".zone.l1 [data-direction='1']");
    await apply();
    await page.locator(".zone.l1 .target",{hasText:"22,0"}).waitFor();
    await nav(6);await click("[data-undo]");await apply();
    await nav(0);
    assert.match(await page.locator(".zone.l1 .target").innerText(),/21,5/);
    await click(".zone.l2 [data-direction='-1']");
    await apply();
    await nav(1);
    assert.ok(await page.locator(".chart").count());
    const csv = page.waitForEvent("download");
    await click('[data-export="trend"]');
    assert.match((await csv).suggestedFilename(),/demo-trend\.csv$/);
    await nav(2);
    await page.fill("#query","huone");
    assert.ok(await page.locator("#main [data-edit]").count()>=2);
    await click("#clear");
    await nav(3);
    assert.equal(await page.locator("svg.chart").count(),2);
    await nav(4);
    assert.ok(await page.locator("[data-edit='l1_mode']").count());
    await nav(5);await click('[data-action="l2_week"]');await click("#save");await apply();
    assert.equal(typeof changes.at(-1).value,"object");
    await nav(7);
    assert.match(await page.locator("#main").innerText(),/Sisäinen simulaattori/);
    for(const width of [385,720,825,965,1030]){
      await page.setViewportSize({width,height:720});
      for(let i=0;i<8;i++){
        await nav(i);
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true,`${width}px, tab ${i}`);
      }
    }
    await nav(0);await click(".zone.l1 [data-direction='1']");
    const service = await context.newPage();
    service.on("pageerror",err=>errors.push(err.message));
    await service.goto(url);
    const fullDashboard = existsSync(join(res,"Service/index.html"));
    const nested = fullDashboard ? service.frameLocator("#e3Console") : service;
    await nested.locator(".lcd .chars").waitFor();
    assert.match(await nested.locator(".zone.l2 .target").innerText(), /20,0/);
    service.once("dialog", dialog=>dialog.accept());
    await nested.locator("#e3Reset").click();
    await nested.locator(".zone.l2 .target",{hasText:"20,5"}).waitFor();
    await page.bringToFront();
    await page.locator("#edit").waitFor({state:"hidden"});
    await nav(6);
    assert.match(await page.locator("#main").innerText(),/Ei muutoksia/);
    if (fullDashboard) {
      await service.locator("[data-page=eh800]").click();
      await service.locator('[data-workspace="eh800"]').waitFor();
      await service.locator("[data-page=eh203]").click();
      await nested.locator(".lcd .chars").waitFor();
    }
    assert.equal(changes.length,4);
    assert.ok(changes.every(x=>x.confirm===true && x.session && Number.isInteger(x.revision)));
    assert.equal(existsSync(join(folder,"eh203-writes.jsonl")),false);
    assert.deepEqual(errors,[]);
    console.log("Studio EH-203 passed · keyboard, controls, undo, schedules, CSV, eight tabs, five sizes, shared session and reset");
  } finally {
    await browser?.close();
    child.stdin.end();
    await exit;
    rmSync(folder,{recursive:true,force:true});
  }
}
test().catch(error=>{console.error(error);process.exitCode=1;});
