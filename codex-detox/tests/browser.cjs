// Optional maintainer check. Only open the disposable report from demo.py.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright');

const {join} = require('node:path');
const {execFileSync} = require('node:child_process');
const {tmpdir} = require('node:os');

async function check(report) {
  const browser = await chromium.launch({channel: 'chrome', chromiumSandbox: true});
  try {
    console.log('Chrome', browser.version());
    for (const width of [1280, 768, 390, 320]) {
      const page = await browser.newPage({viewport: {width, height: 850}, offline: true});
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      page.setDefaultTimeout(5000);
      await page.goto(report);
      assert(await page.isDisabled('#export'));
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
      await page.selectOption('#area', {label: 'Skills'});
      await page.click('#select-visible');
      assert(await page.locator('article input:checked').count() >= 2);
      await page.click('#clear-visible');
      const first = page.locator('article input').first();
      await first.focus();
      await page.keyboard.press('Space');
      assert(await first.isChecked());
      const note = page.locator('textarea').nth(1);
      await note.fill('Preserve this unchecked note ✓');
      assert((await note.getAttribute('aria-label')).startsWith('Comment for Codex on '));
      await page.selectOption('#area', {label: 'All areas'});
      assert.equal(await page.textContent('#count'), '1 selected; 1 comment');
      await page.selectOption('#area', {label: 'Skills'});
      await page.click('#preview');
      const draft = JSON.parse(await page.textContent('#draft'));
      assert.equal(draft.approval, null);
      assert.equal(draft.items.length, 1);
      assert.equal(draft.comments.length, 1);
      assert.notEqual(draft.items[0].id, draft.comments[0].id);
      await page.click('#close');
      assert(await page.locator('#preview:focus').count());
      const ready = page.waitForEvent('download');
      await page.click('#export');
      const path = await (await ready).path();
      assert.deepEqual(JSON.parse(fs.readFileSync(path, 'utf8')), draft);
      assert.match(await page.textContent('#status'), /Download requested/);
      await page.click('#clear-all');
      assert.equal(await page.textContent('#status'), '');
      await note.fill('');
      await page.setInputFiles('#import', path);
      await page.waitForSelector('#status:text("Restored selected")');
      assert.equal(await note.inputValue(), draft.comments[0].text);
      await page.setInputFiles('#import', {name:'bad.json', mimeType:'application/json',
        buffer:Buffer.from(JSON.stringify({...draft, approval:true}))});
      await page.waitForSelector('#status:text("Import stopped")');
      assert.equal(await note.inputValue(), draft.comments[0].text);
      assert.equal(await page.locator('article input:checked').count(), 1);
      assert.deepEqual(errors, []);
      console.log('PASS', width, 'px: layout, filters, keyboard selection, edit status, preview, focus, download, restore, invalid import');
      await page.close();
    }
  } finally {
    await browser.close();
  }
}
async function main() {
  const root = fs.mkdtempSync(join(tmpdir(), 'detox-browser-'));
  try {
    const demo = join(root, 'demo');
    const python = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
    execFileSync(python, ['-B', join(__dirname, '../scripts/demo.py'), '--keep', demo]);
    const result = JSON.parse(fs.readFileSync(join(demo, 'demo-result.json'), 'utf8'));
    await check(pathToFileURL(result.report).href);
  } finally {
    fs.rmSync(root, {recursive: true});
    assert(!fs.existsSync(root));
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
