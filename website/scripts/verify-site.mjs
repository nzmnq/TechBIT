import fs from 'node:fs';
import path from 'node:path';

const OUT_DIR = path.join(process.cwd(), 'out');

const EXPECTED_ROUTES = [
  { path: '/', lang: 'uk', bilingual: true, expectedTypes: ['Organization', 'WebSite', 'Product'] },
  { path: '/yak-pratsiuie/', lang: 'uk', bilingual: true, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList', 'Product'] },
  { path: '/porivniannia/', lang: 'uk', bilingual: false, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList'] },
  { path: '/pytannia/', lang: 'uk', bilingual: false, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList', 'FAQPage'] },
  { path: '/pro-nas/', lang: 'uk', bilingual: true, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList', 'Person'] },
  { path: '/kontakty/', lang: 'uk', bilingual: true, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList'] },
  { path: '/statti/', lang: 'uk', bilingual: false, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList'] },
  { path: '/statti/chomu-hriietsia-stupytsia-na-prychepi/', lang: 'uk', bilingual: false, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList', 'Article'] },
  { path: '/statti/skilky-koshtuie-odne-zaklynene-koleso/', lang: 'uk', bilingual: false, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList', 'Article'] },
  { path: '/statti/iak-pereviriaiut-perehriv-kolis-chotyry-sposoby/', lang: 'uk', bilingual: false, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList', 'Article'] },
  { path: '/statti/chomu-riznytsia-mizh-livym-i-pravym-kolesom-vazhyt-bilshe/', lang: 'uk', bilingual: false, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList', 'Article'] },
  { path: '/statti/pozhezhi-fur-i-prychepiv-zvidky-vony-pochynaiutsia/', lang: 'uk', bilingual: false, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList', 'Article'] },
  { path: '/polityka-konfidentsiinosti/', lang: 'uk', bilingual: false, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList'] },
  { path: '/en/', lang: 'en', bilingual: true, expectedTypes: ['Organization', 'WebSite', 'Product'] },
  { path: '/en/how-it-works/', lang: 'en', bilingual: true, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList', 'Product'] },
  { path: '/en/market/', lang: 'en', bilingual: false, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList'] },
  { path: '/en/team/', lang: 'en', bilingual: true, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList', 'Person'] },
  { path: '/en/contact/', lang: 'en', bilingual: true, expectedTypes: ['Organization', 'WebSite', 'BreadcrumbList'] },
];

const FORBIDDEN_PATTERNS = [
  { label: 'ESP32 chip name', regex: /esp32/i },
  { label: 'ESP-NOW / BLE Coded PHY protocol', regex: /(esp-now|coded phy|\bble\b)/i },
  { label: 'Hardware IC / bus internals', regex: /\b(psram|j1939|lora|pcm1808|mcp6022|ads1118|a7670|msp3525|sdmmc|mosfet|jlcpcb)\b/i },
  { label: 'GitHub link', regex: /github\.com/i },
  { label: 'студент / курсова / університет / акселератор', regex: /(студент|курсов|університет|акселератор)/i },
  { label: 'запобігає / запобігання / захищає', regex: /(запобіга|захищає)/i },
  { label: 'prevents (English promise)', regex: /\bprevents\b/i },
  { label: 'пілот / MVP', regex: /(пілот|\bmvp\b)/i },
];

const errors = [];
const titles = new Map();
const descriptions = new Map();

function routeToHtmlFile(routePath) {
  if (routePath === '/') return path.join(OUT_DIR, 'index.html');
  const trimmed = routePath.replace(/^\/|\/$/g, '');
  return path.join(OUT_DIR, trimmed, 'index.html');
}

function stripScriptsAndStyles(html) {
  return html
    .replace(/<script[\s\S]*?<\/script>/gi, ' ')
    .replace(/<style[\s\S]*?<\/style>/gi, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

// 1. Check required static root files
for (const file of ['404.html', 'robots.txt', 'sitemap.xml', 'llms.txt', 'og/og-uk.png', 'og/og-en.png']) {
  const fullPath = path.join(OUT_DIR, file);
  if (!fs.existsSync(fullPath)) {
    errors.push(`Missing required static output file: out/${file}`);
  }
}

// 2. Check robots.txt rules
const robotsPath = path.join(OUT_DIR, 'robots.txt');
if (fs.existsSync(robotsPath)) {
  const robotsTxt = fs.readFileSync(robotsPath, 'utf-8');
  for (const bot of [
    'Googlebot',
    'Bingbot',
    'OAI-SearchBot',
    'ChatGPT-User',
    'PerplexityBot',
    'Claude-SearchBot',
    'Claude-User',
    'GPTBot',
    'ClaudeBot',
    'CCBot',
    'Google-Extended',
    'Applebot-Extended',
    'Bytespider',
    'meta-externalagent',
  ]) {
    if (!robotsTxt.includes(bot)) {
      errors.push(`robots.txt is missing user-agent rule for: ${bot}`);
    }
  }
  if (!robotsTxt.includes('sitemap.xml')) {
    errors.push('robots.txt does not reference sitemap.xml');
  }
}

// 3. Check sitemap.xml contains all routes
const sitemapPath = path.join(OUT_DIR, 'sitemap.xml');
const sitemapXml = fs.existsSync(sitemapPath) ? fs.readFileSync(sitemapPath, 'utf-8') : '';

// 4. Inspect each generated HTML page
for (const route of EXPECTED_ROUTES) {
  const htmlPath = routeToHtmlFile(route.path);
  if (!fs.existsSync(htmlPath)) {
    errors.push(`Missing HTML file for route ${route.path}: ${htmlPath}`);
    continue;
  }

  const html = fs.readFileSync(htmlPath, 'utf-8');
  const visibleText = stripScriptsAndStyles(html);

  if (visibleText.length < 400) {
    errors.push(`Route ${route.path} has suspiciously short static HTML text (${visibleText.length} chars)`);
  }

  // html lang
  const langMatch = html.match(/<html[^>]*\blang="([^"]+)"/i);
  if (!langMatch || langMatch[1] !== route.lang) {
    errors.push(`Route ${route.path} expected <html lang="${route.lang}">, got: ${langMatch ? langMatch[1] : 'none'}`);
  }

  // exactly one h1
  const h1Matches = html.match(/<h1\b[^>]*>/gi) || [];
  if (h1Matches.length !== 1) {
    errors.push(`Route ${route.path} expected exactly 1 <h1>, found ${h1Matches.length}`);
  }

  // unique title
  const titleMatch = html.match(/<title>([^<]+)<\/title>/i);
  if (!titleMatch) {
    errors.push(`Route ${route.path} missing <title>`);
  } else {
    const title = titleMatch[1].trim();
    if (titles.has(title)) {
      errors.push(`Duplicate <title> "${title}" on ${route.path} and ${titles.get(title)}`);
    }
    titles.set(title, route.path);
  }

  // unique description
  const descMatch = html.match(/<meta\s+name="description"\s+content="([^"]+)"/i);
  if (!descMatch) {
    errors.push(`Route ${route.path} missing meta description`);
  } else {
    const desc = descMatch[1].trim();
    if (descriptions.has(desc)) {
      errors.push(`Duplicate meta description on ${route.path} and ${descriptions.get(desc)}`);
    }
    descriptions.set(desc, route.path);
  }

  // canonical
  const canonicalMatch = html.match(/<link\s+rel="canonical"\s+href="([^"]+)"/i);
  if (!canonicalMatch || !canonicalMatch[1].endsWith(route.path)) {
    errors.push(`Route ${route.path} invalid canonical: ${canonicalMatch ? canonicalMatch[1] : 'none'}`);
  }

  // hreflang check
  const hreflangMatches = [...html.matchAll(/<link\s+rel="alternate"\s+hrefLang="([^"]+)"\s+href="([^"]+)"/gi)];
  const langs = hreflangMatches.map((m) => m[1].toLowerCase()).sort();
  if (route.bilingual) {
    for (const needed of ['en', 'uk', 'x-default']) {
      if (!langs.includes(needed)) {
        errors.push(`Bilingual route ${route.path} missing hreflang="${needed}" (found: ${langs.join(', ')})`);
      }
    }
  } else if (langs.length > 0) {
    errors.push(`Monolingual route ${route.path} should not emit hreflang tags, found: ${langs.join(', ')}`);
  }

  // Open Graph image
  if (!/property="og:image"/i.test(html)) {
    errors.push(`Route ${route.path} missing og:image`);
  }

  // JSON-LD parse & schema checks
  const jsonLdMatches = [...html.matchAll(/<script\s+type="application\/ld\+json">([\s\S]*?)<\/script>/gi)];
  const foundTypes = new Set();
  for (const match of jsonLdMatches) {
    try {
      const parsed = JSON.parse(match[1]);
      if (parsed['@type']) {
        foundTypes.add(parsed['@type']);
      }
      if (parsed['@type'] === 'Product') {
        if ('offers' in parsed || 'aggregateRating' in parsed || 'review' in parsed) {
          errors.push(`Route ${route.path} Product JSON-LD must not include offers, price, or reviews`);
        }
      }
    } catch (err) {
      errors.push(`Route ${route.path} invalid JSON-LD block: ${err.message}`);
    }
  }
  for (const requiredType of route.expectedTypes) {
    if (!foundTypes.has(requiredType)) {
      errors.push(`Route ${route.path} missing JSON-LD @type="${requiredType}" (found: ${[...foundTypes].join(', ')})`);
    }
  }

  // Forbidden content check (visible text)
  for (const rule of FORBIDDEN_PATTERNS) {
    if (rule.regex.test(visibleText)) {
      errors.push(`Route ${route.path} contains forbidden term (${rule.label})`);
    }
  }

  // Sitemap presence
  if (!sitemapXml.includes(`${route.path}</loc>`)) {
    errors.push(`sitemap.xml missing route: ${route.path}`);
  }
}

if (errors.length > 0) {
  console.error(`FAIL: ${errors.length} verification error(s):`);
  for (const err of errors) {
    console.error(`  - ${err}`);
  }
  process.exit(1);
}

console.log(`PASS: All ${EXPECTED_ROUTES.length} routes, sitemap.xml, robots.txt, llms.txt, JSON-LD, hreflang, and forbidden-term checks succeeded.`);
