import assert from 'node:assert/strict';
import {chromium} from 'playwright-core';
const browser = await chromium.launch({channel:'chrome'});
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on('pageerror', e=>errors.push(e.message));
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
  assert.deepEqual(errors,[]);
} finally { await browser.close(); }
