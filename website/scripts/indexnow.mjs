/*
 * Tells Bing and the other IndexNow search engines about new or changed pages.
 * Google does not take part in IndexNow: it reads the sitemap from Search Console.
 *
 *   npm run indexnow -- --all                    every page of the live sitemap (once, after the launch)
 *   npm run indexnow -- /statti/nova-stattia/    only these pages (after every new or edited page)
 *
 * Run it after the deploy: it reads the live site. Do not resend pages that did not change,
 * search engines treat that as spam. Protocol: https://www.indexnow.org/documentation
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const SITE_URL = 'https://wheelguard.pp.ua';
const PUBLIC_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'public');

function stop(message) {
  console.error(message);
  process.exit(1);
}

const args = process.argv.slice(2);
if (args.length === 0) {
  stop('Usage: npm run indexnow -- --all | npm run indexnow -- /path/ [/path/ ...]');
}

// The key is public: its file on the site proves that the request comes from the site owner.
const keyFile = fs.readdirSync(PUBLIC_DIR).find((name) => /^[0-9a-f]{32}\.txt$/.test(name));
if (!keyFile) stop('No IndexNow key file in public/');
const key = path.parse(keyFile).name;

const liveKey = await fetch(`${SITE_URL}/${keyFile}`);
if (!liveKey.ok || (await liveKey.text()).trim() !== key) {
  stop(`${SITE_URL}/${keyFile} is not on the live site yet (HTTP ${liveKey.status}). Deploy first.`);
}

const sitemap = await (await fetch(`${SITE_URL}/sitemap.xml`)).text();
const livePages = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map((match) => match[1]);
const urlList = args.includes('--all') ? livePages : args.map((page) => new URL(page, SITE_URL).href);

const unknown = urlList.filter((url) => !livePages.includes(url));
if (urlList.length === 0 || unknown.length > 0) {
  stop(`Not in the live sitemap: ${unknown.join(', ') || 'the sitemap is empty'}`);
}

const response = await fetch('https://api.indexnow.org/indexnow', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json; charset=utf-8' },
  body: JSON.stringify({ host: new URL(SITE_URL).host, key, urlList }),
});
// 200: accepted. 202: accepted, the key is still being checked (normal for the first request).
if (response.status !== 200 && response.status !== 202) {
  stop(`IndexNow refused the request: HTTP ${response.status} ${await response.text()}`);
}
console.log(`IndexNow accepted ${urlList.length} page(s), HTTP ${response.status}:`);
for (const url of urlList) console.log(`  ${url}`);
