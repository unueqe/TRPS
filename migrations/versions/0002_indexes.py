"""indexes for concrete queries

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-27
"""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    # find_by_musician(): WHERE musician_id = $1 ORDER BY starts_at DESC LIMIT $2
    # ("My bookings", user path; conflict K-2, MVP).
    op.execute("""
        CREATE INDEX bookings_musician_recent_idx
            ON bookings (musician_id, starts_at DESC)
    """)

    # Free slots of a room for a date — FR-02, NFR-01 (ADR-0005):
    # WHERE room_id = $1 AND status IN ('created', 'paid')
    #   AND starts_at >= $2 AND starts_at < $3 ORDER BY starts_at.
    # Partial: cancelled and withdrawn bookings do not occupy the room.
    op.execute("""
        CREATE INDEX bookings_room_active_start_idx
            ON bookings (room_id, starts_at)
            WHERE status IN ('created', 'paid')
    """)

    # Overlap search on a room — FR-03 (AC-03.2).
    # The index is created by the bookings_no_overlap exclusion constraint:
    # a separate (room_id, starts_at) index does not express interval overlap
    # and is not chosen by the query plan (verified in step 10, data-notes.md).


def downgrade() -> None:
    op.execute("DROP INDEX bookings_room_active_start_idx")
    op.execute("DROP INDEX bookings_musician_recent_idx")
