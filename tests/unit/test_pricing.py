"""Pricing rules: full coverage, rounding and tariff boundaries."""

from datetime import UTC, datetime, time
from decimal import Decimal

import pytest

from booking.domain.errors import InvalidAmount, TariffUnavailable
from booking.domain.models import TimeRange
from booking.domain.pricing import Tariff, price

DAY = datetime(2030, 10, 14, tzinfo=UTC)
DAY_RATE = Tariff(time(8), time(18), Decimal("500"))
EVENING_RATE = Tariff(time(18), time(22), Decimal("800"))


def _period(start_hour: int, end_hour: int, *, minute: int = 0) -> TimeRange:
    return TimeRange(
        DAY.replace(hour=start_hour, minute=minute),
        DAY.replace(hour=end_hour, minute=minute),
    )


def test_price_uses_one_tariff() -> None:
    result = price(_period(9, 10), [DAY_RATE])
    assert result.amount == Decimal("500.00")


def test_price_sums_partial_hours_and_rounds_once() -> None:
    result = price(_period(17, 20), [DAY_RATE, EVENING_RATE])
    assert result.amount == Decimal("2100.00")


def test_price_rounds_half_up_to_kopecks() -> None:
    half_kopeck = Tariff(time(8), time(18), Decimal("0.005"))
    result = price(_period(9, 10), [half_kopeck])
    assert result.amount == Decimal("0.01")


def test_price_accepts_exact_upper_amount_boundary() -> None:
    for amount in ("99999999.98", "99999999.99"):
        rate = Tariff(time(8), time(18), Decimal(amount))
        assert price(_period(9, 10), [rate]).amount == Decimal(amount)


def test_price_rejects_amount_above_upper_boundary() -> None:
    rate = Tariff(time(8), time(18), Decimal("100000000.00"))
    with pytest.raises(TariffUnavailable):
        price(_period(9, 10), [rate])


def test_price_rejects_uncovered_interval() -> None:
    with pytest.raises(TariffUnavailable):
        price(_period(9, 10), [])
    with pytest.raises(TariffUnavailable):
        price(_period(17, 19), [DAY_RATE])


def test_price_rejects_overlapping_tariffs() -> None:
    overlapping = Tariff(time(9), time(12), Decimal("400"))
    with pytest.raises(TariffUnavailable):
        price(_period(9, 11), [DAY_RATE, overlapping])


def test_price_skips_tariffs_outside_the_period() -> None:
    earlier = Tariff(time(8), time(10), Decimal("500"))
    current = Tariff(time(10), time(11), Decimal("600"))
    later = Tariff(time(11), time(12), Decimal("700"))
    result = price(_period(10, 11), [earlier, current, later])
    assert result.amount == Decimal("600.00")


def test_price_skips_empty_tariff_before_the_covering_one() -> None:
    earlier = Tariff(time(8), time(10), Decimal("500"))
    current = Tariff(time(10), time(11), Decimal("600"))
    result = price(_period(10, 11), [earlier, current])
    assert result.amount == Decimal("600.00")


def test_price_rejects_amount_that_rounds_to_zero() -> None:
    # 0.005 minus a hair: the extra 1 micro-unit in the running total tips it over
    # the half-kopeck boundary, so starting the total at one is observable.
    tiny = Tariff(time(8), time(18), Decimal("0.0049999999998"))
    with pytest.raises(InvalidAmount):
        price(_period(9, 10), [tiny])


def test_price_skips_empty_tariff_after_the_covering_one() -> None:
    # A zero-length tariff after the covering one must be skipped, not treated as a gap.
    current = Tariff(time(10), time(11), Decimal("600"))
    empty = Tariff(time(10, 30), time(10, 30), Decimal("500"))
    assert price(_period(10, 11), [current, empty]).amount == Decimal("600.00")
