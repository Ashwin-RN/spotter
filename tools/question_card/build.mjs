// Builds the question card into app/cards/answer.js and answer.css, the 2 files the app serves. It runs on a PC and never on the
// live server.
//   node build.mjs [a folder of packages]     its own node_modules when none is named
import { createHash } from 'node:crypto';
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = fileURLToPath(new URL('.', import.meta.url)), to = resolve(here, '../../app/cards'), kept = resolve(process.argv[2] ?? `${here}node_modules`);
const text = file => readFileSync(file, 'utf8').replaceAll('\r\n', '\n');
const wanted = JSON.parse(text(`${here}package.json`)), has = name => JSON.parse(text(`${kept}/${name}/package.json`)).version;
for (const [name, version] of Object.entries({ ...wanted.dependencies, vite: wanted.devDependencies.vite }))
  if (has(name) !== version) throw new Error(`${name} ${version} is asked for, and ${has(name)} is there.`);

// What the 2 files were made from. A test holds it against the source, so an edit without a build is seen (tests/test_answer_page.py).
const made = createHash('sha256');
for (const file of ['package.json', ...readdirSync(`${here}src`).sort().map(f => `src/${f}`)]) made.update(`${file}\n${text(here + file)}`);

process.env.NODE_ENV = 'production';
const { build } = await import(pathToFileURL(`${kept}/vite/dist/node/index.js`).href), used = new Set();
const licences = { name: 'licences', generateBundle(_, files) { for (const f of Object.values(files)) for (const id of Object.keys(f.modules ?? {})) { const name = id.replaceAll('\\', '/').split('/node_modules/').at(-1).match(/^(@[^/]+\/[^/]+|[^/]+)\//); if (id.includes('node_modules') && name) used.add(name[1]); } } };
const out = [await build({
  root: here, configFile: false, logLevel: 'warn', publicDir: false, plugins: [licences],
  resolve: { alias: ['react-dom', 'react', 'motion'].map(name => ({ find: new RegExp(`^${name}(?=/|$)`), replacement: `${kept.replaceAll('\\', '/')}/${name}` })), dedupe: ['react', 'react-dom'] },
  build: { target: 'es2022', write: false, cssCodeSplit: false, rollupOptions: { input: `${here}src/main.tsx`, onwarn(w, warn) { if (w.code !== 'MODULE_LEVEL_DIRECTIVE') warn(w); }, output: { format: 'iife', entryFileNames: 'answer.js', assetFileNames: 'answer[extname]' } } }
})].flat()[0].output;
if (out.length !== 2) throw new Error(`2 files are meant, and there are ${out.map(f => f.fileName)}`);

const head = `/* Built from tools/question_card by its build.mjs: change it there. ${made.digest('hex')} */\n`;
for (const f of out) {
  const body = (f.code ?? String(f.source)).replace(/<\/(script|style)/gi, '<\\/$1').trimEnd();
  writeFileSync(`${to}/${f.fileName}`, `${head}${body}\n`); console.log(f.fileName, Math.round(body.length / 1024), 'KB');
}
const licence = name => { const file = readdirSync(`${kept}/${name}`).find(f => /^licen[cs]e/i.test(f)); if (!file) throw new Error(`${name} has no licence file`); return `${name} ${has(name)}\n\n${text(`${kept}/${name}/${file}`).trim()}\n`; };
if (existsSync(to)) writeFileSync(`${to}/LICENCES.txt`, `The packages inside answer.js, each with its licence.\n\n${[...used].sort().map(licence).join(`\n${'-'.repeat(80)}\n\n`)}`);
console.log([...used].sort().join(', '));
