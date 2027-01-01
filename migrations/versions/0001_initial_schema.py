"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-27
"""

from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")

    # USERS from the LR 2G data model. One account table for all roles:
    # musician, owner and moderator are roles of the users context.
    op.execute("""
        CREATE TABLE users (
            id            uuid        PRIMARY KEY,
            email         text        NOT NULL,
            password_hash text        NOT NULL,
            display_name  text        NOT NULL,
            contact_info  text,
            role          text        NOT NULL DEFAULT 'musician',
            created_at    timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT users_email_unique        UNIQUE (email),
            CONSTRAINT users_email_not_blank     CHECK (length(trim(email)) > 0),
            CONSTRAINT users_password_not_blank  CHECK (length(trim(password_hash)) > 0),
            CONSTRAINT users_display_name_not_blank CHECK (length(trim(display_name)) > 0),
            CONSTRAINT users_role_allowed
                CHECK (role IN ('musician', 'owner', 'moderator'))
        )
    """)

    # VENUES from the LR 2G model. address is the natural key (AC-01.2).
    op.execute("""
        CREATE TABLE venues (
            id                uuid        PRIMARY KEY,
            owner_id          uuid        NOT NULL,
            name              text        NOT NULL,
            address           text        NOT NULL,
            status            text        NOT NULL DEFAULT 'pending',
            moderation_reason text,
            moderated_by      uuid,
            created_at        timestamptz NOT NULL DEFAULT now(),
            updated_at        timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT venues_address_unique    UNIQUE (address),
            CONSTRAINT venues_name_not_blank    CHECK (length(trim(name)) > 0),
            CONSTRAINT venues_address_not_blank CHECK (length(trim(address)) > 0),
            CONSTRAINT venues_status_allowed
                CHECK (status IN ('draft', 'pending', 'approved', 'rejected')),
            -- Invariant И-10: a rejected venue has a moderation reason.
            CONSTRAINT venues_rejected_has_reason
                CHECK (
                    status <> 'rejected'
                    OR (moderation_reason IS NOT NULL AND length(trim(moderation_reason)) > 0)
                ),
            CONSTRAINT venues_owner_fk
                FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE RESTRICT,
            CONSTRAINT venues_moderated_by_fk
                FOREIGN KEY (moderated_by) REFERENCES users(id) ON DELETE SET NULL
        )
    """)

    # ROOMS from the LR 2G model. A room is part of the Venue aggregate.
    op.execute("""
        CREATE TABLE rooms (
            id          uuid        PRIMARY KEY,
            venue_id    uuid        NOT NULL,
            name        text        NOT NULL,
            equipment   text        NOT NULL DEFAULT '',
            is_active   boolean     NOT NULL DEFAULT true,
            created_at  timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT rooms_venue_name_unique UNIQUE (venue_id, name),
            CONSTRAINT rooms_name_not_blank     CHECK (length(trim(name)) > 0),
            CONSTRAINT rooms_venue_fk
                FOREIGN KEY (venue_id) REFERENCES venues(id) ON DELETE CASCADE
        )
    """)

    # TARIFFS from the LR 2G model. weekday is NULL when the tariff applies every day.
    op.execute("""
        CREATE TABLE tariffs (
            id          uuid          PRIMARY KEY,
            room_id     uuid          NOT NULL,
            weekday     text,
            starts_at   time          NOT NULL,
            ends_at     time          NOT NULL,
            amount      numeric(10, 2) NOT NULL,
            created_at  timestamptz   NOT NULL DEFAULT now(),
            CONSTRAINT tariffs_weekday_allowed
                CHECK (
                    weekday IS NULL
                    OR weekday IN ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
                ),
            CONSTRAINT tariffs_hours_ordered CHECK (starts_at < ends_at),
            CONSTRAINT tariffs_amount_positive CHECK (amount > 0),
            CONSTRAINT tariffs_room_fk
                FOREIGN KEY (room_id) REFERENCES rooms(id) ON DELETE CASCADE
        )
    """)

    # BOOKINGS from the LR 2G model.
    op.execute("""
        CREATE TABLE bookings (
            id            uuid          PRIMARY KEY,
            room_id       uuid          NOT NULL,
            musician_id   uuid          NOT NULL,
            starts_at     timestamptz   NOT NULL,
            ends_at       timestamptz   NOT NULL,
            status        text          NOT NULL DEFAULT 'created',
            amount        numeric(10, 2),
            transaction_id text,
            paid_at       timestamptz,
            cancel_reason text,
            cancelled_by  uuid,
            cancelled_at  timestamptz,
            created_at    timestamptz   NOT NULL DEFAULT now(),

            CONSTRAINT bookings_room_fk
                FOREIGN KEY (room_id) REFERENCES rooms(id) ON DELETE RESTRICT,
            CONSTRAINT bookings_musician_fk
                FOREIGN KEY (musician_id) REFERENCES users(id) ON DELETE RESTRICT,
            CONSTRAINT bookings_cancelled_by_fk
                FOREIGN KEY (cancelled_by) REFERENCES users(id) ON DELETE SET NULL,

            -- Invariant И-1: a half-open interval is positive.
            CONSTRAINT bookings_period_positive CHECK (ends_at > starts_at),
            CONSTRAINT bookings_status_allowed
                CHECK (status IN ('created', 'paid', 'cancelled', 'withdrawn', 'completed')),
            -- Invariant И-3: when the prepayment is calculated it is positive.
            -- amount stays NULL until the tariff calculation is implemented (LR 4B).
            CONSTRAINT bookings_amount_positive CHECK (amount IS NULL OR amount > 0),
            CONSTRAINT bookings_paid_consistent
                CHECK (
                    status <> 'paid'
                    OR (paid_at IS NOT NULL AND transaction_id IS NOT NULL AND amount IS NOT NULL)
                ),
            -- Invariant И-4: a withdrawn booking has a reason.
            -- cancelled_by is not required: ON DELETE SET NULL may clear it.
            CONSTRAINT bookings_withdrawn_has_reason
                CHECK (
                    status <> 'withdrawn'
                    OR (cancel_reason IS NOT NULL AND length(trim(cancel_reason)) > 0)
                ),
            -- A cancelled or withdrawn booking has an end moment.
            CONSTRAINT bookings_cancelled_at_consistent
                CHECK ((status IN ('cancelled', 'withdrawn')) = (cancelled_at IS NOT NULL))
        )
    """)

    # Rule "a room is not taken by two overlapping bookings".
    # LR 2B ruled it is not an aggregate invariant: it needs other instances.
    # The database sees all rows and expresses it exactly, guarding against
    # a race of two concurrent requests that the in-code check cannot stop.
    # The interval is half-open '[)': touching is not overlapping
    # (AC-03.3 from LR 2A, TimeRange.overlaps from LR 3B).
    op.execute("""
        ALTER TABLE bookings ADD CONSTRAINT bookings_no_overlap
            EXCLUDE USING gist (
                room_id WITH =,
                tstzrange(starts_at, ends_at, '[)') WITH &&
            ) WHERE (status IN ('created', 'paid'))
    """)

    # Refresh tokens of ADR-0004. Only the hash is stored, never the token itself.
    op.execute("""
        CREATE TABLE refresh_tokens (
            token_hash  text        PRIMARY KEY,
            user_id     uuid        NOT NULL,
            expires_at  timestamptz NOT NULL,
            revoked_at  timestamptz,
            created_at  timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT refresh_tokens_token_hash_not_blank CHECK (length(trim(token_hash)) > 0),
            CONSTRAINT refresh_tokens_expiry_future CHECK (expires_at > created_at),
            CONSTRAINT refresh_tokens_user_fk
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE refresh_tokens")
    op.execute("DROP TABLE bookings")
    op.execute("DROP TABLE tariffs")
    op.execute("DROP TABLE rooms")
    op.execute("DROP TABLE venues")
    op.execute("DROP TABLE users")
    op.execute("DROP EXTENSION IF EXISTS btree_gist")
