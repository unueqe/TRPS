-- Rooms for development and tests. Fixed identifiers, as for users and venues.
INSERT INTO rooms (id, venue_id, name, equipment) VALUES
    ('11111111-1111-1111-1111-111111111111',
     'dddddddd-dddd-dddd-dddd-ddddddddddd1',
     'Зал 1', 'барабаны, усилитель, микрофоны'),
    ('11111111-1111-1111-1111-111111111112',
     'dddddddd-dddd-dddd-dddd-ddddddddddd1',
     'Зал 2', 'фортепиано, микрофоны'),
    ('11111111-1111-1111-1111-111111111113',
     'dddddddd-dddd-dddd-dddd-ddddddddddd1',
     'Зал 3', 'гитарный стек, барабаны')
ON CONFLICT (id) DO NOTHING;
