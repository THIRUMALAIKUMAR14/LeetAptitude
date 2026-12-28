// Progressive k6 load test for STAGING environments only (NEVER run against production).
// Usage: k6 run -e BASE_URL=https://staging.example.com loadtest/k6_smoke.js
import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE = (__ENV.BASE_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');
const ALLOW_PROD = __ENV.ALLOW_PROD_LOADTEST === '1';

// Safety guard: refuse non-local, non-staging hosts unless explicitly overridden.
const isSafeTarget =
  /^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/i.test(BASE) ||
  /staging|preview|dev|test/i.test(BASE);

if (!isSafeTarget && !ALLOW_PROD) {
  throw new Error(
    `Refusing to load-test non-staging URL: ${BASE}. Set ALLOW_PROD_LOADTEST=1 only with explicit approval.`
  );
}

export const options = {
  stages: [
    { duration: '30s', target: 10 },
    { duration: '30s', target: 50 },
    { duration: '30s', target: 100 },
    { duration: '45s', target: 500 },
    { duration: '45s', target: 1000 },
    { duration: '30s', target: 0 },
  ],
  thresholds: {
    http_req_duration: ['p(95)<500'],
    http_req_failed: ['rate<0.01'],
  },
};

export default function () {
  const h = http.get(`${BASE}/healthz`);
  check(h, { 'healthz 200': (r) => r.status === 200 });

  const r = http.get(`${BASE}/readyz`);
  check(r, { 'readyz 200': (r) => r.status === 200 });

  const root = http.get(`${BASE}/`);
  check(root, { 'landing 200': (r) => r.status === 200 });

  sleep(0.5);
}
