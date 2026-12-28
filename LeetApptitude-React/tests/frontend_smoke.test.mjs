import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

const ROOT = path.resolve(import.meta.dirname, '..');
const SRC = path.join(ROOT, 'src');
const DIST = path.join(ROOT, 'dist');
const DIST_ASSETS = path.join(DIST, 'assets');

function walk(dir) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walk(full));
    else out.push(full);
  }
  return out;
}

test('sanitize.js exports sanitizeSvg and sanitizeKatex with strict rules', () => {
  const code = fs.readFileSync(path.join(SRC, 'utils', 'sanitize.js'), 'utf8');
  assert.match(code, /import DOMPurify from 'dompurify'/);
  assert.match(code, /export function sanitizeSvg/);
  assert.match(code, /export function sanitizeKatex/);
  for (const tag of ["'script'", "'foreignObject'", "'iframe'", "'object'", "'embed'"]) {
    assert.ok(code.includes(tag), `Missing forbidden tag ${tag}`);
  }
  for (const attr of ["'onerror'", "'onload'", "'onclick'"]) {
    assert.ok(code.includes(attr), `Missing forbidden attr ${attr}`);
  }
});

test('all dangerouslySetInnerHTML sinks use sanitizeSvg or sanitizeKatex', () => {
  const files = walk(SRC).filter((f) => f.endsWith('.jsx'));
  const sinkRe = /dangerouslySetInnerHTML\s*=\s*\{\{\s*__html\s*:\s*([^}]+)\}\}/g;
  let total = 0;
  for (const file of files) {
    const text = fs.readFileSync(file, 'utf8');
    let m;
    while ((m = sinkRe.exec(text)) !== null) {
      total += 1;
      const expr = m[1].trim();
      assert.ok(
        expr.startsWith('sanitizeSvg(') || expr.startsWith('sanitizeKatex('),
        `Unsanitized sink in ${path.relative(ROOT, file)}: ${expr}`
      );
    }
  }
  assert.equal(total, 6, `Expected 6 dangerouslySetInnerHTML sinks, found ${total}`);
});

test('no hardcoded admin email in frontend source or dist bundle', () => {
  const legacy = 'thirumalaikumarc.9489@gmail.com';
  const srcFiles = walk(SRC).filter(
    (f) => (f.endsWith('.js') || f.endsWith('.jsx')) && path.basename(f) !== 'bank.js'
  );
  for (const f of srcFiles) {
    const text = fs.readFileSync(f, 'utf8').toLowerCase();
    assert.ok(!text.includes(legacy), `Hardcoded admin email in ${path.relative(ROOT, f)}`);
  }
  const distJs = fs.readdirSync(DIST_ASSETS).filter((n) => n.endsWith('.js'));
  assert.ok(distJs.length > 0, 'dist/assets must contain built JS files');
  for (const n of distJs) {
    const text = fs.readFileSync(path.join(DIST_ASSETS, n), 'utf8').toLowerCase();
    assert.ok(!text.includes(legacy), `Hardcoded admin email in dist/assets/${n}`);
  }
});

test('dist bundle has zero legacy BOOK or answer-key leaks', () => {
  const needles = [
    'context-36-1-1',
    'Which one of the following is not a prime number',
    'const BOOK=',
    'sourceConflict',
    'native-layout',
  ];
  const distJs = fs.readdirSync(DIST_ASSETS).filter((n) => n.endsWith('.js'));
  for (const n of distJs) {
    const text = fs.readFileSync(path.join(DIST_ASSETS, n), 'utf8');
    for (const needle of needles) {
      assert.ok(!text.includes(needle), `Leak ${needle} found in dist/assets/${n}`);
    }
  }
});

test('dist/index.html contains accessible skip-to-content link', () => {
  const html = fs.readFileSync(path.join(DIST, 'index.html'), 'utf8');
  assert.match(html, /class="skip-link"/);
  assert.match(html, /Skip to main content/);
});
