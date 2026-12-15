from design_harness import Held

from loft import Bench

# The one check that ties the two halves of the design. The holes come from the board's file and
# the post axes from the built case, so neither half is trusted to describe the other.


def test_every_mounting_hole_sits_over_a_post(bench: Bench, held: Held) -> None:
    held.measure(bench.case_report().post_offset_mm)
