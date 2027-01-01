-- Tariffs for development and tests. Fixed identifiers, as for rooms.
-- weekday is NULL: the tariff applies every day.
INSERT INTO tariffs (id, room_id, weekday, starts_at, ends_at, amount) VALUES
    ('eeeeeeee-eeee-eeee-eeee-eeeeeeeeeee1',
     '11111111-1111-1111-1111-111111111111',
     NULL, '08:00', '22:00', 1000.00),
    ('eeeeeeee-eeee-eeee-eeee-eeeeeeeeeee2',
     '11111111-1111-1111-1111-111111111112',
     NULL, '08:00', '22:00', 1200.00),
    ('eeeeeeee-eeee-eeee-eeee-eeeeeeeeeee3',
     '11111111-1111-1111-1111-111111111113',
     NULL, '08:00', '22:00', 1500.00)
ON CONFLICT (id) DO NOTHING;
