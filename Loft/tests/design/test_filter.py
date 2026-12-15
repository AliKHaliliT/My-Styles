from design_harness import Held

from loft import Bench

# Each check hands one measured number to the harness. The limits it is judged by, the tools it
# needs and the broken design it must fail on are the brief's, so no number stands here twice.


def test_the_cutoff_sits_inside_its_limits(bench: Bench, held: Held) -> None:
    held.measure(bench.filter_report().cutoff_hz)


def test_the_passband_passes_at_unity_gain(bench: Bench, held: Held) -> None:
    held.measure(bench.filter_report().passband_gain_db)


def test_no_frequency_peaks_above_the_passband(bench: Bench, held: Held) -> None:
    held.measure(bench.filter_report().peaking_db)


def test_the_cutoff_holds_across_the_tolerance_corners(bench: Bench, held: Held) -> None:
    held.measure(bench.filter_report().corner_shift_hz)


def test_the_simulation_agrees_with_the_textbook(bench: Bench, held: Held) -> None:
    held.measure(bench.filter_report().textbook_gap_pct)
