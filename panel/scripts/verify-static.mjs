#!/usr/bin/env node
// verify-static.mjs — the panel's "build": there is nothing to bundle by design
// (zero dependencies, plain ES modules served as-is), so the build step proves
// the static app is loadable instead: every module parses, every relative
// import resolves to a file that exists, and every asset index.html references
// is on disk. Exits non-zero with a file:line list on the first bad state.

import { readFileSync, existsSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../static');
const errors = [];

const jsFiles = execFileSync('find', [`${root}/js`, '-name', '*.js'], { encoding: 'utf8' })
  .trim().split('\n').filter(Boolean);

// 1. every module parses
for (const f of jsFiles) {
  try { execFileSync(process.execPath, ['--check', f], { stdio: 'pipe' }); }
  catch { errors.push(`parse error: ${f}`); }
}

// 2. every static import resolves (regex over the source is honest here:
//    the codebase uses only flat `from './x.js'` specifiers — no dynamic ones)
const specRe = /(?:^|\s)import\s+(?:[\s\S]*?from\s+)?['"](\.[^'"]+)['"]/g;
const seen = new Set();
for (const f of jsFiles) {
  const src = readFileSync(f, 'utf8');
  src.replaceAll('\nimport', ' import');
  for (const m of src.matchAll(specRe)) {
    const target = resolve(dirname(f), m[1]);
    if (!existsSync(target)) errors.push(`${f}: import '${m[1]}' does not resolve`);
    else seen.add(target);
  }
}

// 3. every module is reachable from the entry graph (catches orphans too)
const entries = jsFiles.filter(f => f.endsWith('/main.js'));
const reachable = new Set();
const walk = (f) => {
  if (reachable.has(f) || !existsSync(f)) return; // missing targets already reported above
  reachable.add(f);
  const src = readFileSync(f, 'utf8');
  for (const m of src.matchAll(specRe)) walk(resolve(dirname(f), m[1]));
};
entries.forEach(walk);
for (const f of jsFiles) {
  if (!reachable.has(f) && !f.endsWith('.test.js')) errors.push(`orphan module: ${f}`);
}

// 4. index.html's asset references exist (script src, link href — static/ paths)
const html = readFileSync(`${root}/index.html`, 'utf8');
for (const m of html.matchAll(/(?:src|href)="(static\/[^"]+)"/g)) {
  if (!existsSync(resolve(root, '..', m[1]))) errors.push(`index.html references missing asset: ${m[1]}`);
}

if (errors.length) {
  console.error(`panel build: ${errors.length} problem(s):`);
  for (const e of errors) console.error('  ✖ ' + e);
  process.exit(1);
}
console.log(`panel build: OK — ${jsFiles.length} modules parse, imports resolve, assets present`);
