const { test } = require('node:test');
const assert = require('node:assert/strict');
const { seed } = require('./seed-backend.cjs');

test('seed refuses external MongoDB hosts before loading or connecting to MongoDB', async () => {
  await assert.rejects(seed('/not-used', 'mongodb://database.example.invalid:27017/wanderlust_ci'), /Seed accepts only/);
});
test('seed refuses application databases and an unspecified database', async () => {
  for (const uri of ['mongodb://127.0.0.1:27017/wanderlust', 'mongodb://localhost:27017/']) {
    await assert.rejects(seed('/not-used', uri), /Seed accepts only/);
  }
});
test('seed refuses credentials even on the CI database', async () => {
  await assert.rejects(seed('/not-used', 'mongodb://placeholder:placeholder@localhost:27017/wanderlust_ci'), /Seed accepts only/);
});
test('seed refuses connection options that could redirect the connection', async () => {
  await assert.rejects(seed('/not-used', 'mongodb://localhost:27017/wanderlust_ci?replicaSet=other'), /Seed accepts only/);
});
