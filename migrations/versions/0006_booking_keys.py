"""Scope booking retries to a musician for 24 hours."""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE idempotency_keys (
            musician_id uuid NOT NULL REFERENCES users(id),
            key uuid NOT NULL,
            fingerprint text NOT NULL,
            booking_id uuid NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
            expires_at timestamptz NOT NULL DEFAULT (now() + interval '24 hours'),
            PRIMARY KEY (musician_id, key)
        )
    """)
    op.execute("CREATE INDEX booking_keys_expiry ON idempotency_keys (expires_at)")


def downgrade() -> None:
    op.execute("DROP TABLE idempotency_keys")
