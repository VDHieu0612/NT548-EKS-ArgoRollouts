// Uses real Jest from an existing disposable backend install; no MongoDB needed.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { validSummary } = require('./run-backend-tests.cjs');

const modules = process.env.NT548_JEST_NODE_MODULES;
if (!modules || !fs.existsSync(path.join(modules, 'jest/bin/jest.js'))) {
  throw new Error('Set NT548_JEST_NODE_MODULES to node_modules of a disposable backend npm ci install.');
}

function fixture(body) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'nt548-jest-fixture-'));
  const executable = path.join(modules, 'jest/bin/jest.js').replaceAll('\\', '/');
  fs.writeFileSync(path.join(dir, 'package.json'), JSON.stringify({
    scripts: { test: `node "${executable}"` },
    jest: { globalTeardown: './teardown.cjs', testMatch: ['**/*.test.cjs'] },
  }));
  fs.writeFileSync(path.join(dir, 'teardown.cjs'), 'module.exports = () => process.exit(0);');
  if (body !== null) fs.writeFileSync(path.join(dir, 'sample.test.cjs'), body);
  try {
    return spawnSync(process.execPath, [path.join(__dirname, 'run-backend-tests.cjs'), dir], {
      encoding: 'utf8', timeout: 30000,
    });
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

test('passing Jest suite with process.exit(0) teardown is accepted', () => {
  const r = fixture('test("passes", () => expect(1).toBe(1));');
  assert.equal(r.status, 0, r.stdout + r.stderr);
  assert.match(r.stdout, /Independent Jest result/);
});
test('failed assertion remains a failure even when teardown exits zero', () => {
  const r = fixture('test("fails", () => expect(1).toBe(2));');
  assert.equal(r.status, 1, r.stdout + r.stderr);
  assert.match(r.stdout, /"failed":1/);
});
test('skipped assertion cannot create a green job', () => {
  const r = fixture('test("passes", () => expect(1).toBe(1)); test.skip("skipped", () => {});');
  assert.equal(r.status, 1, r.stdout + r.stderr);
});
test('empty suite cannot create a green job', () => {
  assert.equal(fixture(null).status, 1);
});
test('abrupt exit without reporter result cannot create a green job', () => {
  const r = fixture('process.exit(0);');
  assert.equal(r.status, 1, r.stdout + r.stderr);
});
test('incomplete summary is rejected', () => {
  assert.equal(validSummary({ completed: true, tests: 1, passed: 1 }), false);
});
