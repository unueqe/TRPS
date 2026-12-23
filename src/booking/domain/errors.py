"""Domain errors. Carry no HTTP status codes."""


class DomainError(Exception):
    """Base class for rule violations."""


class InvalidPeriod(DomainError):
    """The requested interval is not valid on its own."""


class OutsideWorkingHours(DomainError):
    """The interval falls outside the hours the venue is open."""


class BookingTooLong(DomainError):
    """The interval exceeds the allowed duration."""


class RoomAlreadyBooked(DomainError):
    """Another booking occupies the room for an intersecting interval."""
