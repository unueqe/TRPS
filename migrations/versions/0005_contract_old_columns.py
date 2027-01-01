"""contract: drop old cancellation columns

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-27
"""

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    # Contract step of expand-then-contract (release 0.9.2).
    # The reason and the author of a cancellation now live in booking_events.
    op.execute("ALTER TABLE bookings DROP CONSTRAINT bookings_withdrawn_has_reason")
    op.execute("ALTER TABLE bookings DROP COLUMN cancel_reason")
    op.execute("ALTER TABLE bookings DROP COLUMN cancelled_by")


def downgrade() -> None:
    """Partial rollback: the schema returns, the data may not.

    Values are restored from booking_events where possible; changes recorded
    after migration 0004 that have no counterpart in the old columns are lost.
    Documented deliberately.
    """
    op.execute("ALTER TABLE bookings ADD COLUMN cancel_reason text")
    op.execute("""
        ALTER TABLE bookings ADD COLUMN cancelled_by uuid
            REFERENCES users(id) ON DELETE SET NULL
    """)
    op.execute("""
        UPDATE bookings b
           SET cancel_reason = c.reason,
               cancelled_by = c.changed_by
          FROM (
                SELECT DISTINCT ON (booking_id)
                       booking_id,
                       payload->>'reason' AS reason,
                       actor_id AS changed_by
                  FROM booking_events
                 WHERE event_type IN ('BookingCancelled', 'BookingWithdrawn')
                 ORDER BY booking_id, created_at DESC
               ) c
         WHERE c.booking_id = b.id
    """)
    op.execute("""
        ALTER TABLE bookings ADD CONSTRAINT bookings_withdrawn_has_reason
            CHECK (
                status <> 'withdrawn'
                OR (cancel_reason IS NOT NULL AND length(trim(cancel_reason)) > 0)
            )
    """)
