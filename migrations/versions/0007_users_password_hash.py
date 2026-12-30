"""Require encoded Argon2id hashes in users.password_hash."""

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE users ADD CONSTRAINT users_hash_is_argon2id
        CHECK (password_hash ~
            '^[$]argon2id[$]v=19[$]m=[0-9]+,t=[0-9]+,p=[0-9]+[$][A-Za-z0-9+/]+[$][A-Za-z0-9+/]+$')
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP CONSTRAINT users_hash_is_argon2id")
