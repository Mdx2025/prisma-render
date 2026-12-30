// Run from the repository root with build/studio and Playwright Chromium.
// Use a fresh local worker, not an editor that holds someone's document.
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const { chromium } = require('playwright');

async function reopen(page) {
  const opened = await page.evaluate(async () => {
    const by = id => document.getElementById(id);
    const dialog = by('fit-dialog');
    const sample = document.createElement('canvas');
    sample.width = 96;
    sample.height = 128;
    const blob = await new Promise(resolve => sample.toBlob(resolve));
    const files = new DataTransfer();
    files.items.add(new File([blob], 'second.png', { type: 'image/png' }));
    by('fit-btn').click();
    by('fit-height').value = 185;
    const closed = new Promise(resolve => dialog.addEventListener('close', resolve, { once: true }));
    // Reopen in the same task, before the first close event is delivered.
    by('fit-cancel').click();
    by('fit-btn').click();
    by('fit-file').files = files.files;
    by('fit-file').dispatchEvent(new Event('change', { bubbles: true }));
    await closed;
    return [dialog.open, by('fit-height').valueAsNumber, by('fit-file').files[0]?.name];
  });
  assert.deepEqual(opened, [true, 150, 'second.png'], 'stale close reset the next photo');
  await page.locator('#fit-photo').waitFor({ state: 'visible' });
  assert.deepEqual(await page.locator('#fit-photo').evaluate(e => [e.width, e.height]), [96, 128]);
  assert(await page.locator('#fit-submit').isEnabled());
  await page.keyboard.press('Escape');
  await page.locator('#fit-dialog').waitFor({ state: 'hidden' });
}

async function correctLevel(page) {
  const field = page.locator('#fill-value');
  const original = await field.inputValue();
  for (const mm of [132, 129]) {
    const reply = page.waitForResponse(r => r.url().endsWith('/api/edit'));
    await field.fill(String(mm));
    await field.press('Enter');
    if (mm === 132) {
      assert.equal((await reply).status(), 400);
      await page.locator('#toast.is-on').filter({ hasText: 'reach the cap' }).waitFor();
      assert.equal(await field.inputValue(), original);
    } else {
      assert.equal((await reply).status(), 200);
      await page.waitForFunction(() => Number(document.querySelector('#fill-value').value) === 129);
      assert.equal(await page.locator('#toast').textContent(), '', 'stale error after accepted edit');
    }
  }
  await page.locator('#undo-btn').click();
  await page.waitForFunction(v => document.querySelector('#fill-value').value === v, original);
}

async function run() {
  const server = spawn('python3', ['-u', 'editor/server.py', '--host', '127.0.0.1',
    '--port', '0', '--scene', 'study:perfume'], { stdio: ['ignore', 'pipe', 'inherit'] });
  const exited = once(server, 'exit');
  const lines = createInterface({ input: server.stdout });
  let browser;
  try {
    const { value: line } = await lines[Symbol.asyncIterator]().next();
    assert.match(line, /^LISTENING http:\/\/127\.0\.0\.1:\d+$/);
    browser = await chromium.launch({ executablePath: process.env.PRISMA_CHROMIUM });
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.goto(line.split(' ')[1] + '/?device=cpu');
    await page.locator('#fill-value').waitFor();
    await reopen(page);
    await correctLevel(page);
    assert.deepEqual(errors, []);
    console.log('PASS close/reopen image ownership, stopper rejection, correction and undo');
  } finally {
    lines.close();
    if (server.exitCode === null) server.kill();
    if (browser) await browser.close();
    await exited;
  }
}

run().catch(err => { console.error(err); process.exitCode = 1; });
