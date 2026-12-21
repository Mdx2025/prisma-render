const { chromium } = require('playwright');
const { pathToFileURL } = require('node:url');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { dirname, join } = require('node:path');
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_PATH,
    args:['--no-sandbox','--enable-unsafe-swiftshader','--use-angle=swiftshader'],
  });
  try {
    for (const width of [1440, 390, 320, 834, 2560]) {
      const page = await browser.newPage({ offline:true, viewport: { width, height:width===390 ? 844 : 960 },
        reducedMotion:'reduce', hasTouch:width===390 });
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      page.on('console', m => { if (m.type()==='error') errors.push(m.text()); });
      page.on('request', r => { if (/^https?:/.test(r.url())) errors.push(r.url()); });
      if (width===2560) await page.addInitScript(() => HTMLCanvasElement.prototype.getContext = () => null);
      await page.goto(pathToFileURL(process.argv[2]).href);
      await page.waitForFunction(() => !document.querySelector('#status').textContent.includes('Cargando'));
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      assert.ok(await page.locator('#poster').isVisible());
      assert.ok(await page.evaluate(() => document.querySelector('#poster').naturalWidth>0));
      await page.click('#green');
      assert.ok(await page.locator('#greenPoster').isVisible());
      assert.ok(await page.evaluate(() => document.querySelector('#greenPoster').naturalWidth===1440));
      assert.ok(await page.locator('#greenDownload').isVisible());
      assert.ok(!await page.locator('#poster').isVisible());
      if (width===1440) {
        await page.screenshot({ path:'build/lacquer-screen.png', fullPage:true });
        for (const [id,name] of [['#download','Espresso.glb'],['#greenDownload','Lacquer.glb']]) {
          const href = await page.getAttribute(id, 'href');
          assert.deepEqual(Buffer.from(href.split(',')[1], 'base64'),
            readFileSync(join(dirname(process.argv[2]),name)));
        }
      }
      await page.click('#chrome');
      assert.ok(await page.locator('#download').isVisible());
      assert.deepEqual(errors,[]);
      if (width===2560) {
        assert.ok(await page.locator('#live').isDisabled());
        assert.match(await page.innerText('#status'), /WebGL/);
        await page.close();
        continue;
      }
      await page.screenshot({ path:'build/cpu-'+width+'.png', fullPage:true });
      await page.click('#live');
      await page.waitForFunction(() => {
        const canvas = document.querySelector('#view');
        const scale = Math.min(2, devicePixelRatio);
        return canvas.clientWidth >= 260 && canvas.width === Math.floor(canvas.clientWidth * scale) &&
          canvas.height === Math.floor(canvas.clientHeight * scale);
      });
      assert.ok(await page.locator('#view').isVisible());
      assert.ok(await page.evaluate(() => [...document.querySelectorAll('button,select')].every(e =>
        e.offsetHeight===48 && e.clientWidth>=e.scrollWidth && parseFloat(getComputedStyle(e).fontSize)>=16)));
      await page.screenshot({ path:'build/model-'+width+'.png', fullPage:true });
      const canvas = page.locator('#view');
      const initial = await canvas.screenshot();
      await page.click('#green');
      assert.ok(!initial.equals(await canvas.screenshot()));
      if (width===1440) await canvas.screenshot({path:'build/lacquer-model.png'});
      await page.click('#chrome');
      await canvas.focus();
      await page.keyboard.press('ArrowLeft');
      assert.ok(!initial.equals(await canvas.screenshot()));
      if (width === 320 || width === 834) {
        assert.deepEqual(errors,[]);
        await page.close();
        continue;
      }
      await page.selectOption('#detail','explode');
      await page.click('#play');
      await page.waitForFunction(() => Number(document.querySelector('#cursor').value)>.15);
      await page.click('#play');
      assert.equal(await page.innerText('#play'),'Animar');
      for (const value of ['tray','gauge','cup','group']) {
        await page.selectOption('#detail',value);
        if (width === 1440) await canvas.screenshot({path:'build/'+value+'.png'});
      }
      await page.click('#wire');
      assert.equal(await page.getAttribute('#wire','aria-pressed'),'true');
      await page.click('#green');
      assert.equal(await page.getAttribute('#wire','aria-pressed'),'true');
      await page.click('#reset');
      assert.equal(await page.inputValue('#detail'),'all');
      assert.equal(await page.inputValue('#cursor'),'0');
      await page.click('#still');
      assert.ok(await page.locator('#controls').evaluate(e=>e.disabled));
      assert.ok(await page.locator('#play').isDisabled());
      assert.deepEqual(errors,[]);
      await page.close();
    }
    console.log('PASS: offline GLB, controls, keyboard, motion and no-WebGL fallback');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode=1; });
