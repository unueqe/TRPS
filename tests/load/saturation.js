// Throughput limit; manual run, no NFR threshold.
import http from 'k6/http';

export const options = { vus: 20, duration: '30s' }; // closed model: no pauses

// Venue time zone is Asia/Omsk (UTC+6): the same date the seed uses.
const today = new Date(Date.now() + 6 * 60 * 60 * 1000).toISOString().slice(0, 10);
const room = __ENV.ROOM_ID || '11111111-1111-1111-1111-111111111111';

export default function () {
  http.get(`${__ENV.BASE_URL}/v1/rooms/${room}/slots?date=${today}`);
}
