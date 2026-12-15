import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from loft.domain.exceptions import MeasurementError
from loft.domain.schemas.circuit import FrequencyResponse, ResponsePoint

# The expected values come from the first-order low-pass, whose gain is known in closed form:
# 3 dB down exactly at its corner, with no peak anywhere. None of them is computed by the reader.


def first_order(corner_hz: float, points_per_decade: int = 100, lift_db: float = 0.0) -> FrequencyResponse:
    frequencies = [10 * 10 ** (step / points_per_decade) for step in range(5 * points_per_decade + 1)]
    return FrequencyResponse(points=tuple(
        ResponsePoint(frequency_hz=frequency, gain_db=lift_db - 10 * math.log10(1 + (frequency / corner_hz) ** 2))
        for frequency in frequencies
    ))


def test_the_cutoff_of_a_first_order_response_is_its_corner() -> None:
    assert first_order(1000.0).cutoff_hz() == pytest.approx(1000.0, rel=1e-3)


@settings(derandomize=True, max_examples=50)
@given(corner_hz=st.floats(min_value=500.0, max_value=50_000.0), lift_db=st.floats(min_value=-20.0, max_value=20.0))
def test_property_the_cutoff_follows_the_corner_whatever_the_passband_gain(corner_hz: float, lift_db: float) -> None:
    # The fall is read against the passband's own level, so a filter with gain is read as truly as one without.
    # The corners start well above the sweep's first frequency, where the passband is read; a corner near that
    # frequency is read high, which the next case pins.
    assert first_order(corner_hz, lift_db=lift_db).cutoff_hz() == pytest.approx(corner_hz, rel=1e-2)


def test_a_corner_near_the_sweep_s_start_is_read_high() -> None:
    # The passband is taken where the sweep starts, at 10 Hz. A response already falling there gives a
    # passband level that is too low, so its fall of 3 dB is found late: by about 4 percent for a corner
    # at 50 Hz, where the first-order gain at 10 Hz is already 0.17 dB down. A sweep starts well below
    # the corner it is to read.
    assert first_order(50.0).cutoff_hz() == pytest.approx(50.0 * math.sqrt(2 * (1 + 0.2**2) - 1), rel=1e-3)


def test_the_cutoff_is_read_between_two_swept_points_and_not_at_one() -> None:
    # A coarse sweep straddles the corner; a reader that returned the nearest swept point would miss by a quarter of a decade.
    assert first_order(1000.0, points_per_decade=4).cutoff_hz() == pytest.approx(1000.0, rel=2e-2)


def test_a_response_that_never_falls_has_no_cutoff() -> None:
    flat = FrequencyResponse(points=(ResponsePoint(frequency_hz=10.0, gain_db=0.0), ResponsePoint(frequency_hz=100.0, gain_db=-1.0)))

    with pytest.raises(MeasurementError):
        flat.cutoff_hz()


def test_the_passband_gain_is_the_gain_at_the_lowest_frequency() -> None:
    assert first_order(1000.0, lift_db=6.0).passband_gain_db() == pytest.approx(6.0, abs=1e-3)


def test_peaking_is_the_rise_of_the_highest_gain_over_the_passband() -> None:
    peaked = FrequencyResponse(points=(
        ResponsePoint(frequency_hz=10.0, gain_db=-1.0),
        ResponsePoint(frequency_hz=100.0, gain_db=2.5),
        ResponsePoint(frequency_hz=1000.0, gain_db=-30.0),
    ))

    assert peaked.peaking_db() == pytest.approx(3.5)
    assert first_order(1000.0).peaking_db() == 0.0
