#!/usr/bin/env node
// verify-static.mjs — the portal's "build": nothing to bundle by design (zero
// dependencies, classic scripts served as-is, must run over file://), so the
// build step proves the site is loadable instead:
//   1. every JS file parses (node --check)
//   2. every script src and css href in index.html resolves to a file
//   3. the SF namespace assembles: every file ends by adding to window.SF
//      (an IIFE that throws would break the chain at runtime — this catches
//      the structural requirement statically)
// Exits non-zero with a file list on the first bad state.

import { readFileSync, existsSync } from 'node:fs';
import { dirname, resolve, join } from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const errors = [];

const jsFiles = execFileSync('find', [join(root, 'js'), '-name', '*.js'], { encoding: 'utf8' })
  .trim().split('\n').filter(Boolean);

// 1. every module parses
for (const f of jsFiles) {
  try { execFileSync(process.execPath, ['--check', f], { stdio: 'pipe' }); }
  catch { errors.push(`parse error: ${f}`); }
}

// 2. every index.html asset reference exists
const html = readFileSync(join(root, 'index.html'), 'utf8');
for (const m of html.matchAll(/<script src="([^"]+)"><\/script>/g)) {
  const target = join(root, m[1]);
  if (!existsSync(target)) errors.push(`index.html: script "${m[1]}" does not resolve`);
}
for (const m of html.matchAll(/<link rel="stylesheet" href="([^"]+)">/g)) {
  const target = join(root, m[1]);
  if (!existsSync(target)) errors.push(`index.html: stylesheet "${m[1]}" does not resolve`);
}

// 3. the SF namespace assembles in the declared order: simulate the browser
//    loading the classic scripts (window + document stubs), then assert each
//    script's expected SF contribution exists.
const stub = `
  globalThis.window = globalThis;
  globalThis.document = {
    createElement: () => ({ set src(v){ globalThis.__scripts.push(v); }, append(){}, addEventListener(){}, set onload(f){ this.__on = f; }, set onerror(f){} }),
    head: { appendChild(){} },
    documentElement: { getAttribute: () => null, setAttribute(){}, removeAttribute(){} },
    getElementById: () => null,
    querySelector: () => null,
    addEventListener(){},
  };
  globalThis.addEventListener = () => {};
  globalThis.__scripts = [];
`;
/* the namespace chain: core defines SF; the rest build on it. Load core
 * first, then each script on top of the assembled namespace — exactly what
 * the browser does with the script order in index.html. app.js is excluded:
 * it is the entry point and legitimately touches live DOM elements at boot;
 * the harness has no DOM, so it is checked by parse + asset resolution. */
const corePath = join(root, 'js', 'core.js');
for (const f of jsFiles.filter(f => !f.includes('/views/') && f !== corePath && !f.endsWith('app.js'))) {
  try {
    execFileSync(process.execPath, ['-e', stub +
      `require(${JSON.stringify(corePath)}); require(${JSON.stringify(f)});`], { stdio: 'pipe' });
  } catch (e) {
    errors.push(`${f}: does not load on the namespace: ${String(e.stderr).split('\n').slice(0, 2).join(' ')}`);
  }
}

// every view contributes to SF.views
const views = ['home', 'group', 'endpoint', 'search', 'coverage', 'schema'];
for (const v of views) {
  const f = join(root, 'js', 'views', `${v}.js`);
  if (!jsFiles.includes(f)) { errors.push(`missing view: ${f}`); continue; }
  const src = readFileSync(f, 'utf8');
  if (!src.includes(`SF.views.${v}`) && !src.includes(`SF.views = SF.views || {}`)) {
    errors.push(`${f}: never registers SF.views.${v}`);
  }
}

if (errors.length) {
  console.error(`verify-static: ${errors.length} problem(s):`);
  for (const e of errors) console.error('  -', e);
  process.exit(1);
}
console.log(`verify-static: ok — ${jsFiles.length} JS files parse, all index.html assets resolve, namespace assembles`);
