from pathlib import Path

import pytest

from loft.domain.schemas.enclosure import Board, Case, Point, SolidSurvey
from loft.services.measurement import CaseSurveyor

# The modeler is stood in for by a hand-written fake that reports a survey the suite chose, so
# what the service derives from a survey is checked against numbers worked by hand.

BOARD = Board(length_mm=50.0, width_mm=40.0, thickness_mm=1.6, hole_diameter_mm=3.2, holes=(Point(x_mm=21.0, y_mm=16.0), Point(x_mm=-21.0, y_mm=-16.0)))
CASE = Case(
    inner_length_mm=52.0, inner_width_mm=42.0, inner_height_mm=20.0, wall_mm=2.0, floor_mm=2.0,
    post_diameter_mm=7.0, post_height_mm=5.0, pilot_diameter_mm=2.5, posts=(Point(x_mm=21.0, y_mm=16.0), Point(x_mm=-21.0, y_mm=-16.0)),
    density_g_per_cm3=1.25, print_up="+z", overhang_limit_degrees=45.0,
)


class ScriptedModeler:

    def __init__(self, survey: SolidSurvey) -> None:
        self.reported = survey
        self.surveyed: list[tuple[Case, Board]] = []

    def survey(self, case: Case, board: Board) -> SolidSurvey:
        self.surveyed.append((case, board))
        return self.reported

    def export(self, case: Case, folder: Path) -> tuple[str, ...]:
        return ()


def survey_with(*axes: tuple[float, float]) -> SolidSurvey:
    return SolidSurvey(volume_mm3=12_000.0, thinnest_wall_mm=1.8, overhang_mm2=0.25, board_clearance_mm=0.9, pilot_axes=tuple(Point(x_mm=x, y_mm=y) for x, y in axes))


def test_what_the_modeler_measured_is_carried_without_change() -> None:
    measures = CaseSurveyor(ScriptedModeler(survey_with((21.0, 16.0), (-21.0, -16.0)))).measure(CASE, BOARD)

    assert (measures.board_clearance_mm, measures.thinnest_wall_mm, measures.overhang_mm2) == (0.9, 1.8, 0.25)


def test_the_mass_is_the_volume_at_the_density_of_the_material() -> None:
    # Twelve cubic centimeters at 1.25 grams each.
    measures = CaseSurveyor(ScriptedModeler(survey_with((21.0, 16.0), (-21.0, -16.0)))).measure(CASE, BOARD)

    assert measures.mass_g == pytest.approx(15.0)


def test_the_post_offset_compares_the_board_s_holes_with_the_axes_on_the_solid() -> None:
    # The case file and the board file agree here, and the solid does not: one axis was built
    # three across and four up from its hole, which only the survey can show.
    measures = CaseSurveyor(ScriptedModeler(survey_with((21.0, 16.0), (-18.0, -12.0)))).measure(CASE, BOARD)

    assert measures.post_offset_mm == pytest.approx(5.0)


def test_the_solid_is_surveyed_once_for_all_five_measures() -> None:
    modeler = ScriptedModeler(survey_with((21.0, 16.0), (-21.0, -16.0)))

    CaseSurveyor(modeler).measure(CASE, BOARD)

    assert modeler.surveyed == [(CASE, BOARD)]
