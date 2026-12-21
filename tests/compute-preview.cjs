// Playwright Chromium, offline file only. Run after building build/prisma.html.
const assert = require('node:assert/strict');
const { pathToFileURL } = require('node:url');
const { chromium } = require('playwright');

(async () => {
  const browser = await chromium.launch({ args: [
    '--no-sandbox', '--enable-unsafe-webgpu', '--enable-unsafe-swiftshader',
    '--use-angle=swiftshader', '--use-vulkan=swiftshader', '--enable-features=Vulkan',
  ] });
  try {
    for (const width of [1160, 390]) {
      const page = await browser.newPage({ viewport: { width, height: 860 }, offline: true });
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      page.on('request', r => { if (/^https?:/.test(r.url())) errors.push(r.url()); });
      if (width === 390) {
        await page.addInitScript(() => Object.defineProperty(navigator, 'gpu', { value: undefined }));
      }
      await page.goto(pathToFileURL('build/prisma.html').href);
      await page.waitForSelector('#choose button:enabled');
      assert.equal(await page.locator('#choose button').count(), 5);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      const run = page.locator('#run');
      await page.locator('#choose button').nth(3).click();
      assert.equal(await page.locator('h1').innerText(), 'Alloy');
      if (width === 390) {
        assert.ok(await run.isDisabled());
        assert.match(await page.locator('#status').innerText(), /unavailable/);
      } else {
        for (let i = 0; i < 2; ++i) {
          await run.click();
          if (!i) {
            await page.waitForSelector('#run:enabled');
            assert.match(await run.innerText(), /Validate in software/);
            await run.click();
          }
          await page.waitForSelector('#run:enabled', { timeout: 180000 });
          assert.equal(await page.locator('#label').innerText(), 'WebGPU render');
          assert.equal(await page.locator('#time').innerText(), '–');
          const psnr = await page.locator('#psnr').innerText();
          assert.ok(psnr === 'Identical' || parseFloat(psnr) > 45);
          await page.locator('#tabs button').last().click();
          assert.match(await page.locator('#label').innerText(), /difference/);
        }
        await page.locator('#choose button').first().click();
        assert.ok(await page.locator('#tabs button').last().isDisabled());
      }
      await page.locator('#gallery button').first().click();
      assert.ok(await page.locator('dialog').isVisible());
      await page.locator('dialog button').click();
      assert.deepEqual(errors, []);
      console.log('PASS: offline WebGPU preview at', width);
      await page.close();
    }
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
