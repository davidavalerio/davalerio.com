// Capture the still image of every view of a map, run from the repo root:
//   node _writing/stills.mjs <map name>
// Each view is drawn by the map's own page in headless Chrome, in light mode,
// at 1200 × 800, and saved to maps/<name>/stills/<view>.jpg. The map pages are
// rebuilt from the current definitions first. The stills are what readers see
// in email, the feed, print and without JavaScript, so they are captured again
// whenever a map's data or views change; run build.py afterward. A turnable
// model has one still, stills/model.jpg, the model as its page opens it.
// The opening view's still is also the map's tile and share card.
// Needs playwright-core in ~/.local/share/site-stills (npm install --prefix there).
import { execFileSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { mkdirSync, readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { serve } from './serve.mjs';

const require = createRequire(join(homedir(), '.local/share/site-stills/node_modules/'));
const { chromium } = require('playwright-core');
const name = process.argv[2];
if (!name) throw new Error('usage: node _writing/stills.mjs <map name>');

if (!process.env.EDITION_PAGE_READY) execFileSync('uv', ['run', '-q', '--no-project', '--with', 'pyyaml', 'python3', '_writing/build.py', '--maps-only'], { stdio: 'inherit' });
const page = readFileSync(`maps/${name}/index.html`, 'utf8');
const def = page.match(new RegExp(`id="map-def-${name}">(.*?)</script>`, 's'));
const views = def ? Object.keys(JSON.parse(def[1].replaceAll('<\\/', '</')).views) : [];
const out = `maps/${name}/stills`;
mkdirSync(out, { recursive: true });

const server = await serve(0);
const port = server.address().port;
const browser = await chromium.launch({ channel: 'chrome', args: ['--use-angle=metal', '--enable-gpu'] });
const tab = await browser.newPage({ viewport: { width: 1200, height: 800 }, colorScheme: 'light', deviceScaleFactor: 1 });
for (const view of views) {
    await tab.goto(`http://127.0.0.1:${port}/maps/${name}/?still=${view}`);
    await tab.waitForFunction(() => document.documentElement.dataset.still === 'ready', null, { timeout: 60000 });
    await tab.waitForTimeout(500);
    await tab.screenshot({ path: `${out}/${view}.jpg`, type: 'jpeg', quality: 86, clip: { x: 0, y: 0, width: 1200, height: 800 } });
    console.log(`${out}/${view}.jpg`);
}
if (!def) {
    // The model in the shape its frame has on the page (1.2 times as wide as tall), kept to the middle 3:2
    await tab.setViewportSize({ width: 1600, height: 1200 });
    await tab.goto(`http://127.0.0.1:${port}/maps/${name}/`);
    await tab.addStyleTag({ content: '.model-stage { position: fixed !important; inset: 0 auto auto 0; z-index: 9; width: 1200px; height: 1000px !important; border: 0 !important; background: var(--paper); }' });
    await tab.waitForSelector('.model-view.ready', { timeout: 60000 });
    await tab.evaluate(() => document.fonts.ready);
    await tab.waitForTimeout(1500);
    await tab.screenshot({ path: `${out}/model.jpg`, type: 'jpeg', quality: 86, clip: { x: 0, y: 100, width: 1200, height: 800 } });
    console.log(`${out}/model.jpg`);
}
await browser.close();
server.close();
