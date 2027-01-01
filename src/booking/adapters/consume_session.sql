DELETE FROM refresh_tokens AS t USING users AS u
WHERE t.token_hash = $1 AND t.user_id = u.id
  AND t.revoked_at IS NULL AND t.expires_at > clock_timestamp()
  AND ($2::uuid IS NULL OR t.user_id = $2)
RETURNING u.id, u.role
