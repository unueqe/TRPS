"""Failure classification decides behaviour: retry or dead letter."""


class TransientFailure(Exception):
    """Temporary: network, timeout, 5xx, 429. Retry with backoff."""


class PermanentFailure(Exception):
    """Permanent: malformed payload, unknown musician, 4xx. Do not retry.

    Retrying a permanent failure forever is a poison message: it occupies
    the consumer and stops the whole queue.
    """


class LeaseHeld(TransientFailure):
    """Another delivery holds the processing lease.

    Wait it out and look again; this does not count as a failed attempt.
    """
