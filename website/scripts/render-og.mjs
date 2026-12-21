// Renders public/og/og-uk.png and og-en.png (1200x630) with headless Chrome.
// Usage: node scripts/render-og.mjs   (set CHROME_PATH if Chrome is elsewhere)
import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const ROOT = resolve(import.meta.dirname, '..');
const CHROME_CANDIDATES = [
  process.env.CHROME_PATH,
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
].filter(Boolean);
const CHROME = CHROME_CANDIDATES.find((candidate) => existsSync(candidate)) ?? CHROME_CANDIDATES[0];
const POSTER = pathToFileURL(join(ROOT, 'public/media/truck-360-poster.webp')).href;
const PHONE = '+380 (96) 923-04-68';

const COPY = {
  uk: {
    lang: 'uk',
    stamp: 'Контроль колісних вузлів',
    title: 'Вчасне попередження про перегрів колеса, гальм і підшипника <span class="hot">в&nbsp;русі.</span>',
    facts: 'Тягач + напівпричіп · без батарейок у колесах · екран 3.5″ у кабіні',
    caption: '<b>Рисунок 1.</b> Огляд встановлення на автопоїзді',
    foot: 'wheelguard.pp.ua · Львів',
  },
  en: {
    lang: 'en',
    stamp: 'Wheel-end monitoring',
    title: 'Early wheel, brake, and hub-bearing overheat warnings <span class="hot">while&nbsp;driving.</span>',
    facts: 'Tractor + semi-trailer · zero wheel batteries · 3.5″ cab screen',
    caption: '<b>Figure 1.</b> Full-rig overview',
    foot: 'wheelguard.pp.ua · Lviv, Ukraine',
  },
};

const wheel = (cls = '') =>
  `<svg class="e ${cls}" viewBox="0 0 100 100"><circle cx="50" cy="50" r="40" fill="none" stroke="currentColor" stroke-width="20"/><rect x="10" y="40" width="80" height="20" fill="currentColor"/></svg>`;

const page = (c) => `<!doctype html><html lang="${c.lang}"><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Roboto+Flex:wdth,wght@25..151,100..1000&display=block" rel="stylesheet">
<style>
*{box-sizing:border-box;margin:0}
html,body{width:1200px;height:630px;overflow:hidden}
body{position:relative;background:#fff;color:#121212;font-family:'Roboto Flex',sans-serif}
.band{height:108px;background:#C2410C;border-bottom:3px solid #c9c9c2;display:flex;align-items:center;justify-content:space-between;padding:0 56px;color:#fff}
.wm{font-weight:800;font-size:54px;line-height:1;letter-spacing:.005em;white-space:nowrap}
.e{display:inline-block;width:.54em;height:.54em;margin:0 .015em;vertical-align:-.015em}
.e.hot{color:#121212}
.by{font-size:17px;font-weight:500;margin-top:6px;letter-spacing:.02em}
.phone{background:#fff;color:#b13c0b;font-family:'JetBrains Mono',monospace;font-weight:700;font-size:21px;padding:13px 20px}
.main{display:grid;grid-template-columns:560px 1fr;gap:44px;padding:40px 56px 0}
.stamp{display:inline-block;border:2px solid #C2410C;color:#b13c0b;font-size:14px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;padding:6px 12px}
h1{margin-top:24px;font-size:57px;font-weight:800;font-variation-settings:"wdth" 84;font-stretch:84%;line-height:1;letter-spacing:-.03em;text-wrap:balance}
h1 .hot{color:#b13c0b}
.facts{margin-top:22px;font-size:19px;line-height:1.4;color:#3d3d3a}
figure{margin-top:6px}
.plate{width:100%;height:318px;background:#000;border:2px solid #121212;overflow:hidden}
.plate img{width:100%;height:100%;object-fit:cover;object-position:center 55%}
figcaption{margin-top:10px;font-size:15px;color:#3d3d3a}
.foot{position:absolute;left:0;right:0;bottom:0;height:62px;border-top:2px solid #121212;display:flex;align-items:center;justify-content:space-between;padding:0 56px;font-family:'JetBrains Mono',monospace;font-size:18px;font-weight:500;color:#3d3d3a;background:#f4f4f1}
</style></head><body>
<div class="band"><div><div class="wm">wh${wheel()}${wheel('hot')}lguard</div><div class="by">by TechBIT</div></div><div class="phone">${PHONE}</div></div>
<div class="main"><div><span class="stamp">${c.stamp}</span><h1>${c.title}</h1><p class="facts">${c.facts}</p></div>
<figure><div class="plate"><img src="${POSTER}" alt=""></div><figcaption>${c.caption}</figcaption></figure></div>
<div class="foot"><span>${c.foot}</span><span>WheelGuard · TechBIT</span></div>
</body></html>`;

const dir = mkdtempSync(join(tmpdir(), 'wg-og-'));
for (const [locale, copy] of Object.entries(COPY)) {
  const html = join(dir, `og-${locale}.html`);
  writeFileSync(html, page(copy));
  const out = join(ROOT, `public/og/og-${locale}.png`);
  execFileSync(CHROME, [
    '--headless=new', '--disable-gpu', '--hide-scrollbars', '--allow-file-access-from-files',
    '--force-device-scale-factor=1', '--window-size=1200,630', '--virtual-time-budget=8000',
    `--screenshot=${out}`, pathToFileURL(html).href,
  ], { stdio: 'pipe' });
  console.log('wrote', out);
}
