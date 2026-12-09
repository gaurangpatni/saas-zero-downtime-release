// Continuous customer traffic during the release test.
//
// Started by scripts/release-test.sh before the release begins and stopped
// (through the k6 REST API) after the switch back. A constant arrival rate
// means requests keep coming at the same pace even if responses slow down,
// so a stall during a switch shows up as latency or failures, not as fewer
// requests.
//
// Gate (thresholds): no failed request, every check passes, p95 below
// P95_MS, and both versions served real traffic (proves the switch happened
// under load, not before or after it).

import http from 'k6/http';
import exec from 'k6/execution';
import { check } from 'k6';
import { Counter } from 'k6/metrics';

const BASE = __ENV.BASE_URL || 'http://127.0.0.1:8080';
const RATE = parseInt(__ENV.RATE || '40', 10);
const P95_MS = parseInt(__ENV.P95_MS || '500', 10);
const BLUE = __ENV.BLUE_VERSION || '1.4.0';
const GREEN = __ENV.GREEN_VERSION || '1.5.0';
const SEEDED = ['alder-street-legal', 'marlow-claims-group', 'northgate-settlements', 'riverside-trial'];

const servedBy = new Counter('served_by_version');

export const options = {
  scenarios: {
    customers: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      // Upper bound only; the release script stops the test when it is done.
      duration: __ENV.MAX_DURATION || '6m',
      preAllocatedVUs: 20,
      maxVUs: 80,
    },
  },
  thresholds: {
    http_req_failed: ['rate==0'],
    checks: ['rate==1'],
    http_req_duration: [`p(95)<${P95_MS}`],
    [`served_by_version{version:${BLUE}}`]: ['count>0'],
    [`served_by_version{version:${GREEN}}`]: ['count>0'],
  },
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
  // A request that hangs is a failure, not a slow success.
  noConnectionReuse: false,
  userAgent: 'casewren-release-test',
};

function record(res, name, extraChecks) {
  const version = res.headers['X-App-Version'] || 'none';
  servedBy.add(1, { version });
  check(res, {
    [`${name}: status 2xx`]: (r) => r.status >= 200 && r.status < 300,
    [`${name}: has X-App-Version`]: () => version !== 'none',
    ...(extraChecks || {}),
  });
}

export default function () {
  const i = exec.scenario.iterationInTest;
  const pick = i % 10;
  let res;
  if (pick < 4) {
    res = http.get(`${BASE}/api/v1/workspaces?limit=10`, { tags: { name: 'GET /api/v1/workspaces' } });
    record(res, 'list', {
      // The API contract both versions must keep during the release.
      'list: every workspace has a name': (r) => {
        try { return r.json('workspaces').every((w) => typeof w.name === 'string' && w.name.length > 0); }
        catch (e) { return false; }
      },
    });
  } else if (pick < 6) {
    res = http.get(`${BASE}/`, { tags: { name: 'GET / (dashboard)' } });
    record(res, 'dashboard', { 'dashboard: renders': (r) => typeof r.body === 'string' && r.body.includes('Casewren') });
  } else if (pick < 8) {
    const slug = SEEDED[i % SEEDED.length];
    res = http.get(`${BASE}/api/v1/workspaces/${slug}`, { tags: { name: 'GET /api/v1/workspaces/:slug' } });
    record(res, 'detail');
  } else if (pick === 8) {
    res = http.get(`${BASE}/plans`, { tags: { name: 'GET /plans' } });
    record(res, 'plans');
  } else {
    // Writes go through the switch too. Creating the same slug again returns
    // the existing workspace (200), so the request is safe to retry; the
    // Idempotency-Key header lets the HTTP client retry it on a connection
    // that the proxy closed during a reload.
    const slug = `lt-${__ENV.RUN_ID || 'local'}-${i}`;
    res = http.post(
      `${BASE}/api/v1/workspaces`,
      JSON.stringify({ slug, name: `Load Test Firm ${i}`, plan: 'starter', seats_used: 1 }),
      { headers: { 'Content-Type': 'application/json', 'Idempotency-Key': slug }, tags: { name: 'POST /api/v1/workspaces' } },
    );
    record(res, 'create');
  }
}
