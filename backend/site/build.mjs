// Keeps a built copy of the site: watches /source (website/), builds in /work and serves the result.
// A failed build changes nothing for the visitor. The folders out/ and .next/ of the project stay untouched.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const SOURCE = '/source', COPY = '/work/copy', LIVE = '/work/live';
const SKIP = new Set(['node_modules', '.next', 'out', '.wrangler', '.DS_Store', 'tsconfig.tsbuildinfo']);
const PAUSE = 3000; // changes come in groups: an article is a text and its pictures
const DONE = '/work/built', LOCK = '/work/copy/node_modules/.installed-lock';

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const read = (file) => { try { return fs.readFileSync(file, 'utf8'); } catch { return ''; } };
const say = (text) => console.log(`[${new Date().toISOString().slice(11, 19)}] ${text}`);

/** Every file of a folder with its size and time, by its path inside the folder. */
function list(root, skip = SKIP, folder = '', found = new Map()) {
  for (const entry of fs.readdirSync(path.join(root, folder), { withFileTypes: true })) {
    if (skip.has(entry.name)) continue;
    const name = path.join(folder, entry.name);
    if (entry.isDirectory()) list(root, skip, name, found);
    else {
      const { size, mtimeMs } = fs.statSync(path.join(root, name));
      found.set(name, `${size} ${Math.round(mtimeMs)}`);
    }
  }
  return found;
}
const state = (files) => [...files].map(([name, stamp]) => `${name} ${stamp}`).sort().join('\n');

/** Makes `to` the same as `from`. New files come first, so a page never asks for a file that is not there yet. */
function mirror(from, to, skip) {
  fs.mkdirSync(to, { recursive: true });
  const [wanted, present] = [list(from, skip), list(to, skip)];
  for (const [name, stamp] of [...wanted].sort(([a], [b]) => a.endsWith('.html') - b.endsWith('.html'))) {
    if (present.get(name) === stamp) continue;
    fs.mkdirSync(path.dirname(path.join(to, name)), { recursive: true });
    fs.copyFileSync(path.join(from, name), path.join(to, name));
    const { atime, mtime } = fs.statSync(path.join(from, name));
    fs.utimesSync(path.join(to, name), atime, mtime);
  }
  for (const name of present.keys()) if (!wanted.has(name)) fs.rmSync(path.join(to, name));
}

function run(command, args) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, { cwd: COPY, stdio: 'inherit' });
    child.on('error', reject);
    child.on('exit', (code) => (code === 0 ? resolve() : reject(new Error(`${command} ${args.join(' ')}: ${code}`))));
  });
}

async function build() {
  mirror(SOURCE, COPY, SKIP);
  const lock = read(path.join(COPY, 'package-lock.json'));
  if (read(LOCK) !== lock) {
    await run('npm', ['ci', '--no-audit', '--no-fund']);
    fs.writeFileSync(LOCK, lock);
  }
  await run('npx', ['next', 'build']);
  mirror(path.join(COPY, 'out'), path.join(LIVE, 'out'), new Set());
  fs.copyFileSync(path.join(COPY, 'wrangler.jsonc'), path.join(LIVE, 'wrangler.jsonc'));
}

let server;
function serve() {
  if (server || !fs.existsSync(path.join(LIVE, 'out', 'index.html'))) return;
  server = spawn('wrangler', ['dev', '--ip', '0.0.0.0', '--port', '8787', '--show-interactive-dev-session=false'],
    { cwd: LIVE, stdio: ['ignore', 'inherit', 'inherit'] });
  server.on('exit', (code) => { console.error(`wrangler: ${code}`); process.exit(1); });
}
for (const signal of ['SIGTERM', 'SIGINT']) process.on(signal, () => { server?.kill(); process.exit(0); });

serve(); // the copy from the last time, until a newer one is ready
// Next asks Google for the fonts, so a build can fail for a moment without any mistake in the site.
let built = read(DONE), failed = '', failures = 0, again = 0;
for (;;) {
  try {
    let now = state(list(SOURCE));
    if (now !== built && (now !== failed || Date.now() > again)) {
      for (let before = ''; before !== now; now = state(list(SOURCE))) { before = now; await wait(PAUSE); }
      say('Збираю сайт');
      try {
        await build();
        fs.writeFileSync(DONE, now);
        [built, failed, failures] = [now, '', 0];
        serve();
        say('Готово, нова версія на місці');
      } catch (error) {
        failures = failed === now ? failures + 1 : 1;
        failed = now;
        const minutes = Math.min(30, 2 ** (failures - 1));
        again = Date.now() + minutes * 60_000;
        say(`Збірка не вдалася, лишається попередня версія. Наступна спроба за ${minutes} хв. ${error.message}`);
      }
    }
  } catch (error) {
    say(`Не вдалося прочитати website/: ${error.message}`); // a file can vanish while it is being read
  }
  await wait(PAUSE);
}
