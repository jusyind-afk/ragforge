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
  }
  assert.deepEqual(errors,[]);
} finally { await browser.close(); }
