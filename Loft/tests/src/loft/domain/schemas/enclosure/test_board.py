import pytest

from loft.domain.exceptions import MeasurementError
from loft.domain.schemas.enclosure import Board, Point


def board_with(*holes: tuple[float, float]) -> Board:
    return Board(length_mm=50.0, width_mm=40.0, thickness_mm=1.6, hole_diameter_mm=3.2, holes=tuple(Point(x_mm=x, y_mm=y) for x, y in holes))


def test_holes_over_their_axes_have_no_offset() -> None:
    board = board_with((21.0, 16.0), (-21.0, -16.0))

    assert board.post_offset_mm((Point(x_mm=-21.0, y_mm=-16.0), Point(x_mm=21.0, y_mm=16.0))) == 0.0


def test_the_offset_is_the_distance_of_the_worst_placed_hole() -> None:
    # One hole sits on its axis and the other is three across and four up from its own, five away.
    board = board_with((21.0, 16.0), (-21.0, -16.0))

    assert board.post_offset_mm((Point(x_mm=21.0, y_mm=16.0), Point(x_mm=-18.0, y_mm=-12.0))) == pytest.approx(5.0)


def test_a_hole_with_no_post_of_its_own_is_measured_to_the_nearest_one() -> None:
    # A missing post is not skipped: its hole is as far off as the nearest post that does exist.
    board = board_with((21.0, 16.0), (-21.0, 16.0))

    assert board.post_offset_mm((Point(x_mm=21.0, y_mm=16.0),)) == pytest.approx(42.0)


def test_a_case_with_no_axis_cannot_be_measured_against() -> None:
    with pytest.raises(MeasurementError):
        board_with((21.0, 16.0)).post_offset_mm(())
