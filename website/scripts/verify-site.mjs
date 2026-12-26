import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const OUT_DIR = path.resolve(__dirname, '..', 'out');
const ARTICLES_DIR = path.resolve(__dirname, '..', 'src', 'content', 'articles');

// The same file name rule as in src/lib/articles.ts. The Set joins `x.md` and `x.mdx`.
const ARTICLE_ROUTES = [
  ...new Set(
    fs
      .readdirSync(ARTICLES_DIR)
      .filter((file) => /^[\w-]+\.mdx?$/.test(file))
      .map((file) => `/statti/${path.parse(file).name}/`)
  ),
];

const EXPECTED_ROUTES = [
  { route: '/', lang: 'uk', expectHreflang: true },
  { route: '/yak-pratsiuie/', lang: 'uk', expectHreflang: true },
  { route: '/porivniannia/', lang: 'uk', expectHreflang: false },
  { route: '/pytannia/', lang: 'uk', expectHreflang: false },
  { route: '/pro-nas/', lang: 'uk', expectHreflang: true },
  { route: '/kontakty/', lang: 'uk', expectHreflang: true },
  { route: '/statti/', lang: 'uk', expectHreflang: false },
  ...ARTICLE_ROUTES.map((route) => ({ route, lang: 'uk', expectHreflang: false })),
  { route: '/polityka-konfidentsiinosti/', lang: 'uk', expectHreflang: false },
  { route: '/en/', lang: 'en', expectHreflang: true },
  { route: '/en/how-it-works/', lang: 'en', expectHreflang: true },
  { route: '/en/market/', lang: 'en', expectHreflang: false },
  { route: '/en/team/', lang: 'en', expectHreflang: true },
  { route: '/en/contact/', lang: 'en', expectHreflang: true },
];

const REQUIRED_STATIC_FILES = [
  '404.html',
  'robots.txt',
  'sitemap.xml',
  'llms.txt',
  '_headers',
  'favicon.svg',
  'favicon.ico',
  'og/og-uk.png',
  'og/og-en.png',
  'og/logo-mark.svg',
  ...['rig', 'module', 'wheel', 'cab', 'trailer'].flatMap((n) => [`media/stage/${n}-1920.webp`, `media/stage/${n}-960.webp`]),
  'media/truck-360-poster.webp',
];

// Compliance, brand, and IP-protection guardrails (never expose internal algorithms or board topology)
const FORBIDDEN_PATTERNS = [
  /\bESP32\b/i,
  /\bPCM1808\b/i,
  /\bMCP6022\b/i,
  /\bADS1118\b/i,
  /\bA7670\b/i,
  /\bMSP3525\b/i,
  /\bCoded PHY\b/i,
  /\bESP-NOW\b/i,
  /\bSDMMC\b/i,
  /\bJLCPCB\b/i,
  /Осьовик/i,
  /студенти/i,
  /курсова/i,
  /університет/i,
  /акселератор/i,
  /\bMVP\b/,
  /запобігає/i,
  /захищає/i,
  /пілот/i,
  /\bprevents\b/i,
  // IP-protection: hide proprietary algorithm math, channel counts, and internal wiring topology
  /парн(е|ого|им|ому)\s+порівнянн/i,
  /axle-pair/i,
  /\bdifferential\b/i,
  /асиметр/i,
  /\basymmetry\b/i,
  /симетричн(ий|о|е)\s+нагрів/i,
  /\bsymmetric\s+(heat|heating|braking)/i,
  /енкодер/i,
  /rotary\s+knob/i,
  /4-канальн/i,
  /4-channel/i,
  /1\s+(рамний\s+)?модуль\s+на\s+4/i,
  /1\s+(frame\s+)?module\s+per\s+4/i,
  /обрив(у)?\s+(кабел|сенсорн)/i,
  /open-cable/i,
  /lorem\s+ipsum/i,
  /lorem@ipsum/i,
  /wheelguard\.com\.ua/i,
];

const errors = [];

function fail(message) {
  errors.push(message);
}

if (!fs.existsSync(OUT_DIR)) {
  console.error(`Build output directory not found: ${OUT_DIR}`);
  process.exit(1);
}

// 1. Verify required static & media files
for (const rel of REQUIRED_STATIC_FILES) {
  const full = path.join(OUT_DIR, rel);
  if (!fs.existsSync(full) || fs.statSync(full).size === 0) {
    fail(`Missing or empty asset: ${rel}`);
  }
}

// Cloudflare free plan: at most 20,000 static files, 25 MiB each
const outFiles = fs.readdirSync(OUT_DIR, { recursive: true, withFileTypes: true }).filter((f) => f.isFile());
if (outFiles.length > 20000) fail(`Too many files for the Cloudflare free plan: ${outFiles.length}`);
for (const f of outFiles) {
  const size = fs.statSync(path.join(f.parentPath, f.name)).size;
  if (size > 25 * 1024 * 1024) fail(`File over 25 MiB: ${f.name}`);
}

const sitemapXml = fs.readFileSync(path.join(OUT_DIR, 'sitemap.xml'), 'utf8');

// 2. Verify all HTML routes
for (const { route, lang, expectHreflang } of EXPECTED_ROUTES) {
  const relFile = route === '/' ? 'index.html' : path.join(route.slice(1), 'index.html');
  const full = path.join(OUT_DIR, relFile);

  if (!fs.existsSync(full)) {
    fail(`Missing built route HTML: ${route} (${relFile})`);
    continue;
  }

  const html = fs.readFileSync(full, 'utf8');

  // Check lang attribute
  const langMatch = /<html[^>]+lang="([^"]+)"/i.exec(html);
  if (!langMatch || langMatch[1] !== lang) {
    fail(`${route}: expected <html lang="${lang}">, got ${langMatch ? langMatch[1] : 'missing'}`);
  }

  // Check title & no duplicate WheelGuard template
  const titleMatch = /<title>([^<]+)<\/title>/i.exec(html);
  if (!titleMatch) {
    fail(`${route}: missing <title>`);
  } else if ((titleMatch[1].match(/WheelGuard/g) || []).length > 1) {
    fail(`${route}: duplicated WheelGuard in title: "${titleMatch[1]}"`);
  }

  // Check meta description
  if (!/<meta\s+name="description"\s+content="[^"]{40,}"/i.test(html)) {
    fail(`${route}: missing or too short meta description`);
  }

  // Check that the page can be indexed: canonical points to itself, no noindex, listed in the sitemap
  const canonical = /<link\s+rel="canonical"\s+href="([^"]+)"/i.exec(html)?.[1];
  if (canonical !== `https://wheelguard.pp.ua${route}`) {
    fail(`${route}: canonical must be the page itself, got ${canonical ?? 'none'}`);
  }
  if (/<meta\s+name="(robots|googlebot|bingbot)"\s+content="[^"]*noindex/i.test(html)) {
    fail(`${route}: noindex on a public page`);
  }
  if (!sitemapXml.includes(`<loc>https://wheelguard.pp.ua${route}</loc>`)) {
    fail(`${route}: not in sitemap.xml`);
  }

  // Check <link rel="alternate" hreflang="..."> strictly inside <head>
  const headHtml = (/<head[\s\S]*?<\/head>/i.exec(html) || [''])[0];
  const hasHreflangUk = /<link[^>]+rel="alternate"[^>]+hreflang="uk"/i.test(headHtml) || /<link[^>]+hreflang="uk"[^>]+rel="alternate"/i.test(headHtml);
  const hasHreflangEn = /<link[^>]+rel="alternate"[^>]+hreflang="en"/i.test(headHtml) || /<link[^>]+hreflang="en"[^>]+rel="alternate"/i.test(headHtml);
  const hasHreflangDefault = /<link[^>]+rel="alternate"[^>]+hreflang="x-default"/i.test(headHtml) || /<link[^>]+hreflang="x-default"[^>]+rel="alternate"/i.test(headHtml);
  if (expectHreflang && (!hasHreflangUk || !hasHreflangEn || !hasHreflangDefault)) {
    fail(`${route}: expected reciprocal uk, en, and x-default <link rel="alternate"> in <head>`);
  }
  if (!expectHreflang && (hasHreflangUk || hasHreflangEn || hasHreflangDefault)) {
    fail(`${route}: unexpected cross-locale <link rel="alternate" hreflang> in <head> on single-locale route`);
  }

  // Check single H1
  const h1Matches = html.match(/<h1\b/gi) || [];
  if (h1Matches.length !== 1) {
    fail(`${route}: expected exactly 1 <h1>, found ${h1Matches.length}`);
  }

  // Check valid JSON-LD blocks + IP protection inside JSON-LD too
  const ldMatches = [...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/gi)];
  if (ldMatches.length === 0) {
    fail(`${route}: no JSON-LD structured data found`);
  } else {
    for (const m of ldMatches) {
      try {
        const parsed = JSON.parse(m[1]);
        if (parsed['@type'] === 'Product') {
          fail(`${route}: Product JSON-LD must not be emitted without offers/review/aggregateRating (causes Google Search Console errors)`);
        }
        for (const pattern of FORBIDDEN_PATTERNS) {
          if (pattern.test(m[1])) {
            fail(`${route}: forbidden pattern matched in JSON-LD: ${pattern}`);
          }
        }
      } catch (e) {
        fail(`${route}: invalid JSON-LD block (${e.message})`);
      }
    }
  }

  // Check that every photo, video and poster of an article was published with it
  for (const address of new Set(html.match(/\/media\/articles\/[^"'\\\s<>&)]+/g))) {
    const file = path.join(OUT_DIR, address);
    if (!fs.existsSync(file) || fs.statSync(file).size === 0) {
      fail(`${route}: missing or empty media file: ${address}`);
    }
  }

  // Check WheelGuard branding & required contact presence
  if (!html.includes('WheelGuard')) {
    fail(`${route}: missing WheelGuard brand text`);
  }
  if (!html.includes('+380 (96) 923-04-68')) {
    fail(`${route}: missing verified phone number +380 (96) 923-04-68`);
  }
  if (!html.includes('https://t.me/Techbitcorp')) {
    fail(`${route}: missing verified Telegram URL https://t.me/Techbitcorp`);
  }
  if (!html.includes('techbit.corp@gmail.com')) {
    fail(`${route}: missing verified email techbit.corp@gmail.com`);
  }

  // Strip scripts & styles before checking visible text against forbidden patterns
  const visibleText = html
    .replace(/<script[\s\S]*?<\/script>/gi, ' ')
    .replace(/<style[\s\S]*?<\/style>/gi, ' ')
    .replace(/<[^>]+>/g, ' ');

  for (const pattern of FORBIDDEN_PATTERNS) {
    if (pattern.test(visibleText)) {
      fail(`${route}: forbidden pattern matched: ${pattern}`);
    }
  }
}

// 3. Verify robots.txt, sitemap.xml, and llms.txt contents (including wheelguard.pp.ua & IP checks)
const robotsTxt = fs.readFileSync(path.join(OUT_DIR, 'robots.txt'), 'utf8');
if (!robotsTxt.includes('OAI-SearchBot') || !robotsTxt.includes('GPTBot') || !robotsTxt.includes('wheelguard.pp.ua/sitemap.xml')) {
  fail('robots.txt missing expected AI search/training bot directives or wheelguard.pp.ua sitemap URL');
}

// IndexNow (Bing): one key file in the root, its name and its text are the key
const keyFiles = fs.readdirSync(OUT_DIR).filter((name) => /^[0-9a-f]{32}\.txt$/.test(name));
if (keyFiles.length !== 1 || fs.readFileSync(path.join(OUT_DIR, keyFiles[0]), 'utf8') !== path.parse(keyFiles[0]).name) {
  fail(`IndexNow needs exactly one <key>.txt with the key inside, found: ${keyFiles.join(', ') || 'none'}`);
}

const locCount = (sitemapXml.match(/<loc>/g) || []).length;
if (locCount !== EXPECTED_ROUTES.length) {
  fail(`sitemap.xml expected ${EXPECTED_ROUTES.length} <loc> entries, found ${locCount}`);
}
if (!sitemapXml.includes('https://wheelguard.pp.ua/') || sitemapXml.includes('wheelguard.com.ua')) {
  fail('sitemap.xml must reference https://wheelguard.pp.ua/ and contain no old wheelguard.com.ua URLs');
}

const llmsTxt = fs.readFileSync(path.join(OUT_DIR, 'llms.txt'), 'utf8');
if (!llmsTxt.includes('WheelGuard') || !llmsTxt.includes('https://wheelguard.pp.ua/') || !llmsTxt.includes('+380 (96) 923-04-68') || /Осьовик/i.test(llmsTxt)) {
  fail('llms.txt failed WheelGuard domain, branding, or contact check');
}
for (const pattern of FORBIDDEN_PATTERNS) {
  if (pattern.test(llmsTxt)) {
    fail(`llms.txt: forbidden pattern matched: ${pattern}`);
  }
}

if (errors.length > 0) {
  console.error(`WheelGuard verification FAILED (${errors.length} issue(s)):`);
  for (const err of errors) {
    console.error(`  - ${err}`);
  }
  process.exit(1);
}

console.log(`WheelGuard verification PASSED: ${EXPECTED_ROUTES.length} static routes, ${REQUIRED_STATIC_FILES.length} required assets, JSON-LD, hreflang, robots.txt, sitemap.xml, llms.txt, and IP/compliance checks all clean.`);
