"""Domain errors. Carry no HTTP status codes."""


class DomainError(Exception):
    """Base class for rule violations."""


class IdempotencyKeyReused(DomainError):
    """A previous request used the same key with different parameters."""


class TariffUnavailable(DomainError):
    """The interval cannot be priced unambiguously."""


class BookingNotFound(DomainError):
    """The booking is absent or not visible to this musician."""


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
