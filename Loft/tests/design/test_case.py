from design_harness import Held

from loft import Bench

# Every number here is taken from the solid the kernel built, never from the parameters the solid
# was built from, so a check can disagree with the design file it started from.


def test_the_board_clears_the_walls(bench: Bench, held: Held) -> None:
    held.measure(bench.case_report().board_clearance_mm)


def test_no_wall_is_too_thin_to_print(bench: Bench, held: Held) -> None:
    held.measure(bench.case_report().thinnest_wall_mm)


def test_the_case_prints_without_support(bench: Bench, held: Held) -> None:
    held.measure(bench.case_report().overhang_mm2)


def test_the_case_stays_under_its_weight(bench: Bench, held: Held) -> None:
    held.measure(bench.case_report().mass_g)
