jest.mock('../../config/db.js', () => ({
  __esModule: true,
  default: jest.fn(),
}));

import request from 'supertest';
import app from '../../server.js';

describe('Integration Tests: Backend release', () => {
  it('exposes a recognizable V2 Canary release marker', async () => {
    const response = await request(app).get('/api/version');

    expect(response.status).toBe(200);
    expect(response.body).toMatchObject({
      service: 'wanderlust-backend',
      release: 'v2-canary',
    });
    expect(response.body.version).toBeDefined();
  });
});
