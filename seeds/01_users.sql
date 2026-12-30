-- Users for development and tests. Identifiers are fixed:
-- examples in the documentation and the API description refer to them.
INSERT INTO users (id, email, password_hash, display_name, contact_info, role) VALUES
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1', 'alice@example.com',
     '$argon2id$v=19$m=65536,t=3,p=4$xGXWOxJNvRi2qZM4TwA/KQ$KngSyvl6o8cYILK1hRgKpVZrNBV2MIJEHOWAVUcIZEQ',
     'Alice', '@alice', 'musician'),
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2', 'bob@example.com',
     '$argon2id$v=19$m=65536,t=3,p=4$ZXXNIkU4//fEFtF2BJy4wA$NoclNilNxEG2aRbNggpFYKK+cz/1HNFbEklSKXkL6EU',
     'Bob', '@bob', 'musician'),
    ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1', 'owner@example.com',
     '$argon2id$v=19$m=65536,t=3,p=4$kZW83zUKh2hC4dI6nEPEiA$D4oe4tthkA8kbrng390OsfM1L2R2HN8yr5eCX8xrmz0',
     'Owner', '+7 900 000-00-00', 'owner'),
    ('cccccccc-cccc-cccc-cccc-ccccccccccc1', 'moderator@example.com',
     '$argon2id$v=19$m=65536,t=3,p=4$83vgLwYoWln5qkQhyw4zvA$h1HMknloIXRzADaM9heQ9DPdAm+ZhOZ1YwCxBZChIwM',
     'Moderator', NULL, 'moderator')
ON CONFLICT (id) DO UPDATE SET password_hash = EXCLUDED.password_hash
WHERE users.email = EXCLUDED.email
  AND users.password_hash = '$argon2id$v=19$m=65536,t=3,p=4$c2VlZHNhbHR2YWx1ZQ$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA';
