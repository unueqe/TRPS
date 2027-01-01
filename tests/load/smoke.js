// Smoke check of NFR-01: GET /v1/rooms/{id}/slots?date=... at 20 requests/s.
import http from 'k6/http';
import { check } from 'k6';

export const options = {
  scenarios: {
    nfr01: {
      executor: 'constant-arrival-rate', // open model: fixed request rate
      rate: 20, // NFR-01: 20 requests per second
      timeUnit: '1s',
      duration: '30s',
      preAllocatedVUs: 20,
      maxVUs: 50,
    },
  },
  thresholds: {
    'http_req_duration{expected_response:true}': ['p(95)<300'], // NFR-01
    'http_req_failed': ['rate==0'], // NFR-01: 0% errors
    // The rate must actually be reached, otherwise the check proves nothing.
    'dropped_iterations': ['count==0'],
  },
};

// Today's date, not a fixed one: the check must not depend on when it runs.
// Venue time zone is Asia/Omsk (UTC+6): the same date the seed uses.
const today = new Date(Date.now() + 6 * 60 * 60 * 1000).toISOString().slice(0, 10);
const room = __ENV.ROOM_ID || '11111111-1111-1111-1111-111111111111';

export default function () {
  const response = http.get(`${__ENV.BASE_URL}/v1/rooms/${room}/slots?date=${today}`);

  check(response, {
    'status is 200': (r) => r.status === 200,
    'slots are listed': (r) => JSON.parse(r.body).length > 0,
  });
}
