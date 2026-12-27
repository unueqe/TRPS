-- Users for development and tests. Identifiers are fixed:
-- examples in the documentation and the API description refer to them.
-- password_hash is a placeholder until registration/password hashing appears in LR 4B.
INSERT INTO users (id, email, password_hash, display_name, contact_info, role) VALUES
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1', 'alice@example.com',
     '$argon2id$v=19$m=65536,t=3,p=4$c2VlZHNhbHR2YWx1ZQ$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA',
     'Alice', '@alice', 'musician'),
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2', 'bob@example.com',
     '$argon2id$v=19$m=65536,t=3,p=4$c2VlZHNhbHR2YWx1ZQ$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA',
     'Bob', '@bob', 'musician'),
    ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1', 'owner@example.com',
     '$argon2id$v=19$m=65536,t=3,p=4$c2VlZHNhbHR2YWx1ZQ$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA',
     'Owner', '+7 900 000-00-00', 'owner'),
    ('cccccccc-cccc-cccc-cccc-ccccccccccc1', 'moderator@example.com',
     '$argon2id$v=19$m=65536,t=3,p=4$c2VlZHNhbHR2YWx1ZQ$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA',
     'Moderator', NULL, 'moderator')
ON CONFLICT (id) DO NOTHING;
