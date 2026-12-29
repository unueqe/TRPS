from datetime import datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from booking.domain.errors import TariffUnavailable
from booking.domain.models import PaymentInfo, TimeRange


class Tariff(NamedTuple):
    start: time
    end: time
    rate: Decimal


def price(period: TimeRange, tariffs: list[Tariff]) -> PaymentInfo:
    """Use local venue time. Round once, after adding all partial hours."""
    cursor = period.starts_at
    total = Decimal(0)
    for tariff in sorted(tariffs):
        start = max(
            period.starts_at, datetime.combine(period.starts_at, tariff.start, cursor.tzinfo)
        )
        end = min(period.ends_at, datetime.combine(period.starts_at, tariff.end, cursor.tzinfo))
        if end <= start:
            continue
        if start != cursor:
            raise TariffUnavailable
        total += tariff.rate * ((end - start) // timedelta(microseconds=1))
        cursor = end
    if cursor != period.ends_at:
        raise TariffUnavailable
    amount = (total / 3_600_000_000).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if amount > Decimal("99999999.99"):
        raise TariffUnavailable
    return PaymentInfo(amount)
