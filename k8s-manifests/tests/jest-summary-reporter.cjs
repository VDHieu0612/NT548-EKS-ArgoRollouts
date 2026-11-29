// Jest calls reporters before globalTeardown. Preserve real results even when
// app/backend/tests/teardown.js exits the Jest process with status zero.
const { writeFileSync } = require('node:fs');
module.exports = class SummaryReporter {
  onRunComplete(_contexts, results) {
    writeFileSync(process.env.NT548_JEST_SUMMARY, JSON.stringify({
      completed: true,
      interrupted: results.wasInterrupted,
      tests: results.numTotalTests,
      passed: results.numPassedTests,
      failed: results.numFailedTests,
      pending: results.numPendingTests,
      todo: results.numTodoTests,
      suites: results.numTotalTestSuites,
      passedSuites: results.numPassedTestSuites,
      failedSuites: results.numFailedTestSuites,
      runtimeErrors: results.numRuntimeErrorTestSuites,
    }), { flag: 'wx' });
  }
};
