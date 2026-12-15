import math

import pytest

from loft.domain.schemas.circuit import Amplifier, LowPassFilter, Part

AMPLIFIER = Amplifier(dc_gain=1e5, gain_bandwidth_hz=1e6, input_ohms=1e12, output_ohms=50.0)


def filter_of(r1: float, r2: float, c1: float, c2: float, resistor_tolerance: float = 0.01, capacitor_tolerance: float = 0.05) -> LowPassFilter:
    return LowPassFilter(
        r1=Part(value=r1, tolerance=resistor_tolerance),
        r2=Part(value=r2, tolerance=resistor_tolerance),
        c1=Part(value=c1, tolerance=capacitor_tolerance),
        c2=Part(value=c2, tolerance=capacitor_tolerance),
        amplifier=AMPLIFIER,
    )


def test_a_butterworth_stage_cuts_off_at_its_natural_frequency() -> None:
    # Equal resistors with the first capacitor twice the second make a quality of one over root two,
    # the one case whose 3 dB point is the natural frequency itself, 1 / (2 pi R sqrt(C1 C2)).
    butterworth = filter_of(10e3, 10e3, 20e-9, 10e-9)

    assert butterworth.textbook_cutoff_hz() == pytest.approx(1 / (2 * math.pi * 10e3 * math.sqrt(20e-9 * 10e-9)), rel=1e-12)


def test_a_sharper_stage_cuts_off_above_its_natural_frequency() -> None:
    # A quality above one over root two lifts the response near the corner, so the 3 dB point moves up.
    natural_hz = 1 / (2 * math.pi * 10e3 * math.sqrt(80e-9 * 10e-9))

    assert filter_of(10e3, 10e3, 80e-9, 10e-9).textbook_cutoff_hz() > natural_hz * 1.2


def test_the_corners_are_every_combination_of_the_four_parts_extremes() -> None:
    corners = filter_of(10e3, 20e3, 30e-9, 40e-9).corners()

    assert len(set(corners)) == 16
    assert sorted({corner.r1.value for corner in corners}) == pytest.approx([9.9e3, 10.1e3])
    assert sorted({corner.r2.value for corner in corners}) == pytest.approx([19.8e3, 20.2e3])
    assert sorted({corner.c1.value for corner in corners}) == pytest.approx([28.5e-9, 31.5e-9])
    assert sorted({corner.c2.value for corner in corners}) == pytest.approx([38e-9, 42e-9])


def test_a_part_with_no_tolerance_has_one_extreme() -> None:
    exact = Part(value=10e3, tolerance=0.0)

    assert exact.extremes() == (exact, exact)
