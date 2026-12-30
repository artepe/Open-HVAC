/* Test the actual static bundle from disk, including dialogs and offline navigation. */
const assert=require("node:assert/strict");
const {join}=require("node:path");
const {pathToFileURL}=require("node:url");
const {chromium}=require("playwright-core");

async function check(browser,width){
  const page=await browser.newPage({viewport:{width,height:820},offline:true,reducedMotion:"reduce"});
  const errors=[];
  page.setDefaultTimeout(5000);
  page.on("pageerror",error=>errors.push(error.message));
  page.on("request",request=>{
    if(/^https?:/.test(request.url())) errors.push("external request");
  });
  await page.goto(pathToFileURL(join(process.argv[2],"index.html")).href);
  for(const lang of ["en","fi"]){
    await page.locator('html[lang="'+lang+'"]').waitFor();
    assert.equal(await page.locator(".languages [aria-current=page]").textContent(),lang.toUpperCase());
    await page.evaluate(async()=>{
      await document.fonts.ready;
      await Promise.all([...document.images].map(img=>{img.loading="eager";return img.decode();}));
    });
    assert(await page.evaluate(()=>document.documentElement.scrollWidth===innerWidth));
    if(width<800){
      await page.locator(".menu").click();
      assert(await page.locator("#navigation").isVisible());
      await page.keyboard.press("Escape");
      assert(!await page.locator("#navigation").isVisible());
    }
    await page.locator(".watch").click();
    await page.locator("#toggle").click();
    for(const [second,level] of [[6,"4"],[18,"3"]]){
      await page.locator("#film input").fill(String(second));
      assert.equal(await page.locator("#level").textContent(),level);
    }
    await page.keyboard.press("Escape");
    for(const [name,count] of [["Recorded-Visit.html",3],["Service-Desk.html",4]]){
      await page.locator('.demo-link[href="'+name+'"]').first().click();
      const frame=page.frameLocator("#demo iframe");
      await frame.locator("#devices button").first().waitFor();
      assert.equal(await frame.locator("#devices button").count(),count);
      assert((await page.locator("#demo a").getAttribute("href")).endsWith(name));
      await page.locator("#demo .close").click();
    }
    for(const brand of ["ouman","lampoassa","nibe","fidelix","thermia","daikin","airfi"]){
      await page.locator('.brands [href="#'+brand+'"]').click();
      await page.locator("#"+brand+"[open]").waitFor();
      assert.equal(await page.locator("details[open]").count(),1);
    }
    if(lang==="en"){
      await page.locator(".languages [lang=fi]").click();
      await page.locator("html[lang=fi] #airfi[open]").waitFor();
    }
  }
  assert.deepEqual(errors,[]);
  await page.close();
}

(async()=>{
  const browser=await chromium.launch({channel:"chrome",headless:true});
  try {
    for(const width of [390,1280]) await check(browser,width);
    console.log("Website mobile, desktop, languages, devices and both offline visits passed");
  } finally {await browser.close();}
})().catch(err=>{console.error(err); process.exitCode=1;});
