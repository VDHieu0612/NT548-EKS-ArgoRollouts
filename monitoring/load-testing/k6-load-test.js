// k6 load test for the NT548 backend canary demo.
//
// Constant request rate (no bursts), hard caps 50 req/s and 60 minutes for the shared lab.
// Environment variables:
//   BASE_URL  (required) http(s)://host[:port], no path. Ingress LB, or a port-forward.
//   PATHS     comma-separated paths, round-robin (default /api/posts)
//   RATE      requests per second (default 5)
//   DURATION  k6 duration, e.g. 30s, 5m, 1h (default 5m)
//   MAX_ERROR_RATE  optional, e.g. 0.05: k6 exits non-zero if the 5xx/network-error rate is higher
//
// Good traffic through the Ingress (backend-stable + canary by weight):
//   docker run --rm -i -e BASE_URL=http://<lb-hostname> -e RATE=5 -e DURATION=10m grafana/k6:0.54.0 run - < monitoring/load-testing/k6-load-test.js
// Fault injection on canary Pods only (/error is not routed by the Ingress, see monitoring/README.md):
//   kubectl port-forward --address 0.0.0.0 svc/backend-canary 5001:80 -n app
//   docker run --rm -i -e BASE_URL=http://host.docker.internal:5001 -e PATHS=/error -e RATE=2 -e DURATION=5m grafana/k6:0.54.0 run - < monitoring/load-testing/k6-load-test.js
import http from 'k6/http';
import { Counter, Rate } from 'k6/metrics';

const MAX_RATE = 50;
const MAX_SECONDS = 3600;

function seconds(text) {
  const match = /^(\d+)(s|m|h)$/.exec(text);
  if (!match) throw new Error(`DURATION must look like 30s, 5m or 1h, got "${text}"`);
  return Number(match[1]) * { s: 1, m: 60, h: 3600 }[match[2]];
}

const BASE_URL = (__ENV.BASE_URL || '').replace(/\/$/, '');
if (!/^https?:\/\/[^/@?#]+$/.test(BASE_URL)) {
  throw new Error('Set BASE_URL=http(s)://host[:port] without path or credentials');
}
const PATHS = (__ENV.PATHS || '/api/posts').split(',').map((p) => p.trim()).filter(Boolean);
if (!PATHS.length || PATHS.some((p) => !p.startsWith('/'))) throw new Error('PATHS must be absolute paths like /api/posts');
const RATE = Number(__ENV.RATE || 5);
if (!Number.isInteger(RATE) || RATE < 1 || RATE > MAX_RATE) throw new Error(`RATE must be an integer 1..${MAX_RATE}`);
const DURATION = __ENV.DURATION || '5m';
if (seconds(DURATION) > MAX_SECONDS) throw new Error('DURATION is capped at 1h');

const serverErrors = new Rate('server_errors'); // 5xx or no response; 4xx is not an error here
const byStatus = new Counter('responses');

const thresholds = {};
if (__ENV.MAX_ERROR_RATE) thresholds.server_errors = [`rate<=${Number(__ENV.MAX_ERROR_RATE)}`];

export const options = {
  scenarios: {
    constant: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: Math.min(RATE * 2, 100),
      maxVUs: Math.min(RATE * 5, 200),
    },
  },
  thresholds,
  summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'p(99)', 'max'],
  userAgent: 'nt548-k6-load-test/1.0',
};

export default function () {
  const path = PATHS[(__ITER + __VU) % PATHS.length];
  const res = http.get(`${BASE_URL}${path}`, { timeout: '5s', tags: { name: path } });
  serverErrors.add(res.status === 0 || res.status >= 500);
  byStatus.add(1, { status: String(res.status), path });
}
