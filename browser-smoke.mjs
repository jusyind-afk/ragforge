import assert from 'node:assert/strict';
import {chromium} from 'playwright-core';
const browser = await chromium.launch({channel:'chrome'});
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on('pageerror', e=>{console.error(e); errors.push(e.message)});
  await page.goto('http://127.0.0.1:8100/');
  for (const width of [1360,375]) {
    await page.setViewportSize({width,height:850});
    await page.screenshot({path:`preview-${width}.png`,fullPage:true});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth<=innerWidth));
    assert.equal(await page.locator('summary b').first().innerText(),'returns.md');
    await page.press('#weight','Home');
    assert.equal(await page.locator('summary b').first().innerText(),'shipping.txt');
    await page.fill('#query','退款');
    assert.match(await page.locator('details a').first().getAttribute('href'),/returns.md#L1-L3/);
    await page.fill('#query','notinthecorpus');
    assert.equal(await page.locator('details').count(),0);
    await page.click('#reset');
  }
  await page.click('a[href="evaluation.html"]');
  await page.waitForSelector('#averages tr');
  assert.equal(await page.locator('#averages tr').count(),4);
  for (const width of [1360,375]) {
    await page.setViewportSize({width,height:850});
    await page.selectOption('#question','q-track-mixed');
    await page.selectOption('#cutoff','1');
    const cosine=page.locator('article').filter({hasText:'Cosine'});
    assert.match(await cosine.innerText(),/Missed shipping.txt#1 · rank 2/);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth<=innerWidth));
    await page.screenshot({path:`preview-evaluation-${width}.png`,fullPage:true});
    const before=await page.innerText('#averages');
    await page.selectOption('#cutoff','2');
    assert.notEqual(await page.innerText('#averages'),before);
    assert.equal(await cosine.locator('.missed').count(),0);
    assert.match(await cosine.innerText(),/RR 0.500/);
    await page.click('#matrix button[title*="parcel ETA"]');
    assert.equal(await page.inputValue('#question'),'q-synonym');
    assert.equal(await page.locator('article .missed').count(),4);
    assert.match(await page.innerText('#details'),/No results/);
  }
  for (const mode of ['demo','local']) {
    await page.goto(`http://127.0.0.1:${mode==='demo'?8100:8200}/knowledge.html`);
    await page.waitForSelector(`#mode[data-mode=${mode}]`);
    await page.click('#answer a[href="#hit-1"]');
    assert.match(await page.locator('#hit-1').textContent(), /reset.md/);
    for (const width of [1360,375]) {
      await page.setViewportSize({width,height:850});
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth<=innerWidth));
      if(mode==='demo') await page.screenshot({path:`preview-${width}.png`,fullPage:true});
    }
    const file={name:'test.md',mimeType:'text/markdown',buffer:Buffer.from('Cobaltfinch meets at noon.')};
    const item=page.locator('#documents li').filter({hasText:'test.md'});
    await page.setInputFiles('#file',file);
    await page.click('#cancel');
    assert.equal(await item.count(),0);
    await page.setInputFiles('#file',file);
    await page.click('#confirm');
    await item.waitFor().catch(async error=>{console.error(mode,await page.textContent('#notice'));throw error});
    await page.fill('#query','cobaltfinch');
    await page.click('#ask');
    await page.locator('#answer').filter({hasText:'noon'}).waitFor();
    await item.locator('button.delete').click();
    await page.click('#confirm');
    await item.waitFor({state:'detached'});
    await page.locator('#evidence article').first().waitFor({state:'detached'});
    assert.doesNotMatch(await page.locator('#answer').textContent(),/noon/);
    await page.click('a[href="evaluation.html"]');
    await page.waitForSelector('#matrix button');
    assert.doesNotMatch(await page.innerText('main'),/Cobaltfinch|test\.md/);
  }
  assert.deepEqual(errors,[]);
} finally { await browser.close(); }
