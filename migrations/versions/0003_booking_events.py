"""booking events

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-27
"""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    # Entity BOOKING_EVENTS of the LR 2G data model: the event journal of a
    # booking (FR-06). It is kept separately from the Booking aggregate.
    op.execute("""
        CREATE TABLE booking_events (
            id          uuid        PRIMARY KEY,
            booking_id  uuid        NOT NULL,
            event_type  text        NOT NULL,
            level       text        NOT NULL DEFAULT 'INFO',
            actor_id    uuid,
            payload     jsonb       NOT NULL DEFAULT '{}'::jsonb,
            created_at  timestamptz NOT NULL DEFAULT now(),

            CONSTRAINT booking_events_booking_fk
                FOREIGN KEY (booking_id) REFERENCES bookings(id) ON DELETE CASCADE,
            CONSTRAINT booking_events_actor_fk
                FOREIGN KEY (actor_id) REFERENCES users(id) ON DELETE SET NULL,
            CONSTRAINT booking_events_type_allowed
                CHECK (event_type IN (
                    'BookingCreated', 'BookingPaid', 'BookingCancelled',
                    'BookingWithdrawn', 'PaymentExpired'
                )),
            CONSTRAINT booking_events_level_allowed
                CHECK (level IN ('INFO', 'WARN', 'ERROR'))
        )
    """)
    # History of a booking: every read goes by booking_id in chronological order.
    op.execute("""
        CREATE INDEX booking_events_booking_idx
            ON booking_events (booking_id, created_at)
    """)


def downgrade() -> None:
    op.execute("DROP TABLE booking_events")
