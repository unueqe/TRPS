INSERT INTO refresh_tokens(token_hash, user_id, expires_at)
VALUES ($1, $2, now() + interval '7 days')
