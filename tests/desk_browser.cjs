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
  await page.locator('[data-review="attention"]').click();
  assert.equal(await page.locator("#overview button").count(),2);
  await page.locator("#overview button").filter({hasText:"NIBE"}).click();
  assert.match(await page.locator("#table").innerText(),/Unavailable/);
  await page.locator("#devices button").first().click();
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
  await page.locator('[data-review="changed"]').click();
  assert.equal(await page.locator("#overview button").count(),1);
  await page.locator("#overview button").click();
  assert.match(await page.locator("#table").innerText(),/21\.5/);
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
  await button("Service report").click();
  const paper=page.frameLocator("#paper");
  await paper.locator("article").first().waitFor();
  const preview=await paper.locator("body").innerText();
  assert.match(preview,/1 matched/);
  assert.doesNotMatch(preview,/Filter switch|21\.5|Boost|fan level/);
  assert.equal(await paper.locator("article").count(),4);
  assert(await paper.locator("body").evaluate(el=>el.scrollWidth===el.clientWidth));
  await page.locator("#paper").evaluate(el=>{
    el.contentWindow.print=()=>el.setAttribute("data-printed","yes");
  });
  await button("Print / PDF").click();
  assert.equal(await page.locator("#paper").getAttribute("data-printed"),"yes");
  const download=page.waitForEvent("download");
  await button("Save text").click();
  const report=await readFile(await (await download).path(),"utf8");
  assert.match(report,/OFFLINE DEMO/);
  assert.match(report,/1 confirmed/);
  assert.doesNotMatch(report,/Filter switch|21\.5|Boost|fan level/);
  await button("Close").click();

  // The host can supply arbitrary site labels. Treat these as text and clear on loss.
  await page.evaluate(async()=>{
    const desk=document.querySelector("open-hvac-desk");
    const devices=desk.devices;
    devices[3].title="<img src=x>";
    devices[3].points[0].name="<script>alert(1)</script>";
    devices[3].points[0].value=null;
    devices[3].points[1].alert=false;
    devices[3].points[1].pending=false;
    devices[0].history.at(-1).followup="different";
    devices[1].points.find(p=>p.name==="Reported fan level").value=2;
    desk.hass={callWS:async()=>devices};
    await desk.update();
  });
  assert.equal(await page.locator("open-hvac-desk img, open-hvac-desk script").count(),0);
  await page.locator('[data-review="attention"]').click();
  assert.equal(await page.locator("#overview img, #overview script").count(),0);
  assert.match(await page.locator("#overview").innerText(),/<img src=x>/);
  await page.locator('[data-review="attention"]').click();
  await button("Service report").click();
  await paper.locator("article").first().waitFor();
  const followup=await paper.locator("body").innerText();
  assert.doesNotMatch(followup,/alert\(1\)|img src|Filter switch/);
  assert.match(followup,/1 differed/);
  assert.match(followup,/1 changed after a matching reading/);
  assert.match(followup,/1 lost/);
  assert.match(followup,/1 cleared/);
  await button("Close").click();
  // A reloaded controller has a new visit ID. Never switch to a different
  // device under an open change dialog, even if its model matches.
  await page.locator("#devices button").first().click();
  await button("Edit L1 room temperature setpoint").click();
  await page.evaluate(async()=>{
    const desk=document.querySelector("open-hvac-desk");
    desk.devices[0].id="replacement";
    await desk.update();
  });
  assert.equal(await page.locator("#dialog").isVisible(),false);
  assert.equal(await page.locator("#choose").isVisible(),true);
  assert.equal(await page.locator("#device").isVisible(),false);
  await page.locator("#devices button").first().click();
  await button("Changed").click();
  assert.match(await page.locator("#table").innerText(),/Set a baseline/);
  await button("Service report").click();
  await page.evaluate(async()=>{
    const desk=document.querySelector("open-hvac-desk");
    desk.hass={callWS:async()=>{throw Error("offline");}};
    await desk.update();
  });
  assert.equal(await page.locator("#device").isVisible(),false);
  assert.equal(await page.locator("#review").isVisible(),false);
  assert.equal(await button("Service report").isDisabled(),true);
  assert.deepEqual(errors,[]);
  await page.close();
}

async function sampleVisit(browser, path, width) {
  const page=await browser.newPage({viewport:{width,height:880},offline:true,acceptDownloads:true});
  const errors=[];
  page.on("pageerror", e=>errors.push(e.message));
  page.on("request", r=>{ if(/^https?:/.test(r.url())) errors.push("external request"); });
  page.setDefaultTimeout(5000);
  await page.goto(pathToFileURL(path).href);
  await page.getByText("Simulated archive",{exact:true}).waitFor();
  assert.equal(await page.locator("#devices button").count(),3);
  assert.equal(await page.locator(".edit,[data-tab=control]").count(),0);
  await page.locator("#recording summary").click();
  assert.equal(await page.locator("#recording .event").count(),5);
  const recording=await page.locator("#recording").innerText();
  assert.match(recording,/2 only between first and last scan/);
  assert.match(recording,/Scan 3 · \+10 s/);
  assert.match(recording,/Scan 4 · \+15 s/);
  assert.equal(await page.locator("#recording .event").filter({hasText:"Cleared"}).count(),2);
  await page.locator("[data-review=attention]").click();
  assert.equal(await page.locator("#overview button").count(),3);
  assert(await page.locator("open-hvac-desk").evaluate(el=>el.scrollWidth===el.clientWidth));
  await page.locator("#overview button").filter({hasText:"Thermia"}).click();
  assert.equal(await page.locator("#recording").isVisible(),false);
  assert.match(await page.locator("#table").innerText(),/Unavailable/);
  await page.locator("[data-review=changed]").click();
  assert.equal(await page.locator("#overview button").count(),2);
  await page.locator("#overview button").filter({hasText:"Thermia"}).click();
  assert.doesNotMatch(await page.locator("#table").innerText(),/Unavailable/);
  assert.match(await page.locator("#table").innerText(),/39\.4/);
  await page.locator("#report").click();
  const paper=page.frameLocator("#paper");
  await paper.locator("article").first().waitFor();
  assert.equal(await paper.locator("article").count(),3);
  const download=page.waitForEvent("download");
  await page.locator("#download").click();
  const text=await readFile(await (await download).path(),"utf8");
  for(const copy of [text,await paper.locator("body").innerText()]) {
    assert.match(copy,/SIMULATED RECORDS/);
    assert.match(copy,/3 distinct across 5 scans/);
    assert.match(copy,/2 seen only between first and last scan/);
    assert.match(copy,/1 lost/);
    assert.match(copy,/Active alarms\s+1/);
    assert.match(copy,/Pending acknowledgements\s+1/);
    assert.doesNotMatch(copy,/398\.8|Low pressure ratio|39\.4|Scan 3|2026-/);
  }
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
      await page.locator("#report").click();
      const paper=page.frameLocator("#paper");
      await paper.locator("article").first().waitFor();
      assert.match(await paper.locator("body").innerText(),/Indicator changes \(first vs last\)/);
      assert.match(await paper.locator("body").innerText(),/2 seen only between first and last scan/);
      await page.locator("#closeReport").click();
      // A list total is already an aggregate. Never report it as a single alarm.
      await page.evaluate(async()=>{
        const desk=document.querySelector("open-hvac-desk");
        const list={...desk.devices[0],profile:"fidelix",model:"Fidelix FX-3000-C",points:[
          {key:"active",name:"Site label",value:12,alert:true},
          {key:"ack",name:"Private",value:4,pending:true},
          {key:"unknown",name:"Other",value:123456},
        ]};
        desk.hass={callWS:async()=>[list]};
        await desk.update();
      });
      await page.locator("#report").click();
      await paper.locator("article").first().waitFor();
      const counts=await paper.locator("body").innerText();
      assert.match(counts,/Active alarms\s+12/);
      assert.match(counts,/Pending acknowledgements\s+4/);
      assert.doesNotMatch(counts,/Site label|Private|123456/);
      await page.locator("#closeReport").click();
      await page.locator("[data-review=attention]").click();
      assert.match(await page.locator("#overview").innerText(),/12 active · 4 awaiting acknowledgement/);
    }
    if(process.argv[4]) {
      for(const width of [390,1280]) await sampleVisit(browser,process.argv[4],width);
    }
    console.log("Service Desk mobile, desktop, comparison, preview, report and disconnect passed");
  } finally { await browser.close(); }
})().catch(err=>{console.error(err); process.exitCode=1;});
