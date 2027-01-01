"""Properties of TimeRange.overlaps: true for every interval, not only examples."""

from datetime import UTC, datetime, timedelta

from hypothesis import given
from hypothesis import strategies as st

from booking.domain.models import TimeRange


@st.composite
def time_ranges(draw: st.DrawFn) -> TimeRange:
    start = draw(st.datetimes(max_value=datetime(2099, 12, 31), timezones=st.just(UTC)))
    minutes = draw(st.integers(min_value=1, max_value=24 * 60))
    return TimeRange(start, start + timedelta(minutes=minutes))


@given(time_ranges(), time_ranges())
def test_overlaps_is_symmetric(a: TimeRange, b: TimeRange) -> None:
    assert a.overlaps(b) == b.overlaps(a)


@given(time_ranges())
def test_touching_ranges_never_overlap(a: TimeRange) -> None:
    after = TimeRange(a.ends_at, a.ends_at + timedelta(hours=1))
    assert not a.overlaps(after)
    assert not after.overlaps(a)
