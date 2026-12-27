-- Venues for development and tests. Fixed identifiers, as for users.
INSERT INTO venues (id, owner_id, name, address, status, moderated_by) VALUES
    ('dddddddd-dddd-dddd-dddd-ddddddddddd1',
     'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1',
     'Студия на Ленина',
     'г. Омск, ул. Ленина, 1',
     'approved',
     'cccccccc-cccc-cccc-cccc-ccccccccccc1')
ON CONFLICT (id) DO NOTHING;
