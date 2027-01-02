"""Domain errors. Carry no HTTP status codes."""


class DomainError(Exception):
    """Base class for rule violations."""


class IdempotencyKeyReused(DomainError):
    """A previous request used the same key with different parameters."""


class TariffUnavailable(DomainError):
    """The interval cannot be priced unambiguously."""


class BookingNotFound(DomainError):
    """The booking is absent or not visible to this musician."""


class DuplicateResource(DomainError):
    """A unique address or room name was reused."""


class InvalidTariffs(DomainError):
    """An interval is reversed or covered by multiple rates."""


class InvalidSession(DomainError):
    """Missing, expired or previously consumed session."""


class InvalidCredentials(DomainError):
    """Same response for invalid password and unknown account."""


class InvalidWebhook(DomainError):
    """Unverified payment notification."""


class StateConflict(DomainError):
    """The operation cannot be applied to the current resource state."""


class AccessDenied(DomainError):
    """The role does not allow this operation."""


class InvalidCursor(DomainError):
    """The cursor is malformed or belongs to a different selection."""


class InvalidSelection(DomainError):
    """Exactly one booking filter must be supplied."""


class InvalidPeriod(DomainError):
    """The requested interval is not valid on its own."""


class OutsideWorkingHours(DomainError):
    """The interval falls outside the hours the venue is open."""


class BookingTooLong(DomainError):
    """The interval exceeds the allowed duration."""


class RoomAlreadyBooked(DomainError):
    """Another booking occupies the room for an intersecting interval."""


class RoomNotFound(DomainError):
    """The referenced room does not exist."""


class MusicianNotFound(DomainError):
    """The referenced musician does not exist."""


class InvalidAmount(DomainError):
    """The payment amount must be positive (invariant И-3)."""


class CancellationReasonRequired(DomainError):
    """A booking withdrawn by the owner must have a reason (invariant И-4)."""


class StorageUnavailable(DomainError):
    """The essential storage is unavailable: fail with a clear service error."""
