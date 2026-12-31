-- Conditions of NFR-01: 50 rooms and about 500 bookings in the database.
-- Run after seeds/01_users.sql, 02_venues.sql, 03_rooms.sql, 04_tariffs.sql.
-- Dates are relative to today in the venue time zone (Asia/Omsk).

-- The seed has 3 rooms; add 47 more to make 50.
INSERT INTO rooms (id, venue_id, name, equipment)
SELECT gen_random_uuid(), 'dddddddd-dddd-dddd-dddd-ddddddddddd1', 'Зал ' || n, ''
  FROM generate_series(4, 50) AS n
ON CONFLICT (venue_id, name) DO NOTHING;

-- Every room needs a tariff covering the whole working day.
INSERT INTO tariffs (id, room_id, weekday, starts_at, ends_at, amount)
SELECT gen_random_uuid(), r.id, NULL, '08:00', '22:00', 1000.00
  FROM rooms AS r
 WHERE NOT EXISTS (SELECT 1 FROM tariffs AS t WHERE t.room_id = r.id);

-- 50 rooms x 10 days = 500 bookings. One booking per room per day never overlaps.
WITH days AS (
    SELECT d,
           (date_trunc('day', now() AT TIME ZONE 'Asia/Omsk')
            + d * interval '1 day' + interval '9 hours') AT TIME ZONE 'Asia/Omsk' AS starts_at
      FROM generate_series(0, 9) AS d
), planned AS (
    SELECT r.id AS room_id, days.starts_at, days.starts_at + interval '3 hours' AS ends_at
      FROM rooms AS r CROSS JOIN days
)
INSERT INTO bookings (id, room_id, musician_id, starts_at, ends_at, status, amount)
SELECT gen_random_uuid(), p.room_id, 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1',
       p.starts_at, p.ends_at, 'created', 3000.00
  FROM planned AS p
 WHERE NOT EXISTS (
       SELECT 1 FROM bookings AS b
        WHERE b.room_id = p.room_id AND b.starts_at = p.starts_at
 );
