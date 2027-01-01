"""expand: move cancellation reason and author to booking_events

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-27
"""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    # Expand step of expand-then-contract (release 0.9.0).
    # BOOKING_EVENTS from LR 2G is the general place for booking history:
    # reason and author of a cancellation are stored in the event row.
    # In our project the existing journal replaces the separate
    # booking_status_changes table from the demo methodical guide.
    op.execute("""
        ALTER TABLE booking_events ADD CONSTRAINT booking_events_withdrawn_has_reason
            CHECK (
                event_type <> 'BookingWithdrawn'
                OR (
                    payload ? 'reason'
                    AND COALESCE(length(trim(payload->>'reason')), 0) > 0
                )
            )
    """)

    # Move existing data: no cancellation reason is lost.
    op.execute("""
        INSERT INTO booking_events
            (id, booking_id, event_type, level, actor_id, payload, created_at)
        SELECT
            gen_random_uuid(),
            id,
            CASE status
                WHEN 'cancelled' THEN 'BookingCancelled'
                WHEN 'withdrawn' THEN 'BookingWithdrawn'
            END,
            'INFO',
            cancelled_by,
            jsonb_build_object(
                'from_status', CASE WHEN paid_at IS NOT NULL THEN 'paid' ELSE 'created' END,
                'to_status', status,
                'reason', cancel_reason,
                'source', 'migration_0004'
            ),
            cancelled_at
          FROM bookings
         WHERE status IN ('cancelled', 'withdrawn')
    """)


def downgrade() -> None:
    op.execute("DELETE FROM booking_events WHERE payload->>'source' = 'migration_0004'")
    op.execute("ALTER TABLE booking_events DROP CONSTRAINT booking_events_withdrawn_has_reason")
