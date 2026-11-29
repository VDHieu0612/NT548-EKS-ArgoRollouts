const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

function npmCli() {
  const name = process.platform === 'win32' ? 'npm.cmd' : 'npm';
  for (const dir of (process.env.PATH || '').split(path.delimiter)) {
    const executable = path.join(dir, name);
    if (!fs.existsSync(executable)) continue;
    const real = fs.realpathSync(executable);
    const cli = process.platform === 'win32'
      ? path.join(path.dirname(real), 'node_modules/npm/bin/npm-cli.js') : real;
    if (fs.existsSync(cli)) return cli;
  }
  throw new Error('npm CLI was not found alongside the Node installation.');
}

function validSummary(s) {
  const counts = ['tests', 'passed', 'failed', 'pending', 'todo', 'suites', 'passedSuites', 'failedSuites', 'runtimeErrors'];
  return s.completed === true && s.interrupted === false
    && counts.every(k => Number.isInteger(s[k]) && s[k] >= 0)
    && s.tests > 0 && s.suites > 0 && s.passed === s.tests && s.passedSuites === s.suites
    && s.failed === 0 && s.pending === 0 && s.todo === 0 && s.failedSuites === 0 && s.runtimeErrors === 0;
}

function run(backendDir) {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'nt548-jest-'));
  const summaryFile = path.join(temp, 'summary.json');
  try {
    const child = spawnSync(process.execPath, [npmCli(), 'test', '--', '--runInBand',
      '--reporters=default', `--reporters=${path.join(__dirname, 'jest-summary-reporter.cjs')}`], {
      cwd: backendDir,
      env: { ...process.env, CI: 'true', NT548_JEST_SUMMARY: summaryFile },
      stdio: 'inherit', timeout: 240000,
    });
    if (child.error || child.signal || child.status !== 0) throw new Error('npm test failed or timed out.');
    if (!fs.existsSync(summaryFile)) throw new Error('Jest did not produce a completed result; refusing a false pass.');
    const summary = JSON.parse(fs.readFileSync(summaryFile, 'utf8'));
    console.log('Independent Jest result:', JSON.stringify(summary));
    if (!validSummary(summary)) throw new Error('Jest reported failed, skipped, incomplete or empty tests.');
    return 0;
  } catch (error) {
    console.error(error.message);
    return 1;
  } finally {
    fs.rmSync(temp, { recursive: true, force: true });
  }
}

if (require.main === module) {
  process.exitCode = run(path.resolve(process.argv[2] || path.join(__dirname, '../..', 'app/backend')));
}
module.exports = { run, validSummary };
