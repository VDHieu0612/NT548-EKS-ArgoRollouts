jest.mock('../../config/db.js', () => ({
  __esModule: true,
  default: jest.fn(),
}));

import request from 'supertest';
import app from '../../server.js';

const originalFailureMode = process.env.DEMO_BACKEND_FAILURE;

beforeAll(() => {
  process.env.DEMO_BACKEND_FAILURE = 'true';
});

afterAll(() => {
  if (originalFailureMode === undefined) {
    delete process.env.DEMO_BACKEND_FAILURE;
  } else {
    process.env.DEMO_BACKEND_FAILURE = originalFailureMode;
  }
});

describe('Integration Tests: Auto-abort failure demo', () => {
  it('keeps the rollout health probe successful', async () => {
    const response = await request(app).get('/health');

    expect(response.status).toBe(200);
    expect(response.body.status).toBe('ok');
  });

  it('returns a 5xx response for application traffic', async () => {
    const response = await request(app).get('/api/posts');

    expect(response.status).toBe(503);
    expect(response.body.error).toBe('Simulated backend failure');
  });
});
