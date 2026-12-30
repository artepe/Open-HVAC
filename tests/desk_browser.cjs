/* End-to-end smoke check against the actual single-file distribution. No network or devices. */
const assert = require("node:assert/strict");
const {readFile} = require("node:fs/promises");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright-core");

async function visit(browser, width) {
  const page = await browser.newPage({viewport:{width, height:880}, acceptDownloads:true});
  page.setDefaultTimeout(4500);
  const errors = [];
  page.on("pageerror", e=>errors.push(e.message));
  page.on("request", r=>{ if (/^https?:/.test(r.url())) errors.push("external request"); });
  await page.goto(pathToFileURL(process.argv[2]).href);
  const button = name=>page.getByRole("button",{name,exact:true});
  await page.getByText("Offline demo",{exact:true}).waitFor();
  assert.equal(await page.locator("#devices button").count(),4);
  assert(await page.locator("open-hvac-desk").evaluate(el=>el.scrollWidth===el.clientWidth));
  await page.locator("#baseline").click();
  await button("Replace baseline").click();
  await button("Changed").click();
  assert.match(await page.locator("#table").innerText(),/No differences/);
  await button("Controls").click();
  await button("Edit L1 room temperature setpoint").click();
  await page.locator("#value").fill("21.5");
  await button("Review change").click();
  await button("Cancel").click();
  assert.equal(await page.locator("#log").isVisible(),false);
  await button("Edit L1 room temperature setpoint").click();
  await page.locator("#value").fill("21.5");
  await button("Review change").click();
  await button("Simulate change").click();
  await button("Changed").click();
  assert.match(await page.locator("#table").innerText(),/21\.5/);
  assert.match(await page.locator("#log").innerText(),/Read back/);
  await page.locator("#devices button").nth(1).click();
  await button("Edit Reported fan level").click();
  await page.locator("#value").selectOption("4");
  await button("Review change").click();
  await button("Simulate change").click();
  await page.locator("#query").fill("fan");
  assert.match(await page.locator("#table").innerText(),/Boost/);
  await page.locator("#devices button").nth(2).click();
  await button("Attention").click();
  assert.match(await page.locator("#table").innerText(),/Unavailable/);
  assert.equal(await page.locator(".edit").count(),0);
  await page.locator("#devices button").nth(3).click();
  await button("Attention").click();
  assert.match(await page.locator("#table").innerText(),/Awaiting acknowledgement/);
  const download=page.waitForEvent("download");
  await button("Save report").click();
  const report=await readFile(await (await download).path(),"utf8");
  assert.match(report,/OFFLINE DEMO/);
  assert.match(report,/1 confirmed/);
  assert.doesNotMatch(report,/Filter switch|21\.5|Boost|fan level/);

  // The host can supply arbitrary site labels. Treat these as text and clear on loss.
  await page.evaluate(async()=>{
    const desk=document.querySelector("open-hvac-desk");
    const devices=desk.devices;
    devices[3].title="<img src=x>";
    devices[3].points[0].name="<script>alert(1)</script>";
    desk.hass={callWS:async()=>devices};
    await desk.update();
  });
  assert.equal(await page.locator("open-hvac-desk img, open-hvac-desk script").count(),0);
  await page.evaluate(async()=>{
    const desk=document.querySelector("open-hvac-desk");
    desk.hass={callWS:async()=>{throw Error("offline");}};
    await desk.update();
  });
  assert.equal(await page.locator("#device").isVisible(),false);
  assert.equal(await button("Save report").isDisabled(),true);
  assert.deepEqual(errors,[]);
  await page.close();
}

(async()=>{
  const browser=await chromium.launch({channel:"chrome",headless:true});
  try {
    for(const width of [390,1280]) await visit(browser,width);
    if(process.argv[3]) {
      const page=await browser.newPage();
      await page.goto(pathToFileURL(process.argv[3]).href);
      await page.getByText("Offline archive",{exact:true}).waitFor({timeout:4000});
      assert.equal(await page.locator(".edit").count(),0);
      assert.match(await page.locator("#devices").innerText(),/Daikin/);
    }
    console.log("Service Desk mobile, desktop, comparison, preview, report and disconnect passed");
  } finally { await browser.close(); }
})().catch(err=>{console.error(err); process.exitCode=1;});
