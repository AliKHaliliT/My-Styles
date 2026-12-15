import math
from pathlib import Path

import pytest

from loft.domain.schemas.enclosure import Board, Case, Point

# The kernel is optional, and without it this suite reports itself skipped and proves nothing.
pytest.importorskip("build123d")

from loft.adapters.modelers.build123d import Build123dModeler  # noqa: E402

# Every expected number is worked by hand from the dimensions below, so the solid the kernel
# builds and the probes that measure it are held to arithmetic and not to themselves.

HOLES = ((21.0, 16.0), (-21.0, 16.0), (21.0, -16.0), (-21.0, -16.0))
BOARD = Board(length_mm=50.0, width_mm=40.0, thickness_mm=1.6, hole_diameter_mm=3.2, holes=tuple(Point(x_mm=x, y_mm=y) for x, y in HOLES))


def case_with(**changes: object) -> Case:
    drawn: dict[str, object] = {
        "inner_length_mm": 52.0, "inner_width_mm": 42.0, "inner_height_mm": 20.0, "wall_mm": 2.0, "floor_mm": 3.0,
        "post_diameter_mm": 7.0, "post_height_mm": 5.0, "pilot_diameter_mm": 2.5, "posts": tuple(Point(x_mm=x, y_mm=y) for x, y in HOLES),
        "density_g_per_cm3": 1.24, "print_up": "+z", "overhang_limit_degrees": 45.0,
    }
    return Case.model_validate({**drawn, **changes})


POST_RING_MM2 = math.pi * (3.5**2 - 1.25**2)
# One probe under each surface triangle as the kernel cuts it, with none cut finer. Every wall of this
# tray is flat or round, so the coarse probes still cross each of them, and the suite stays quick.
COARSE_MM = 1000.0


def test_the_volume_is_the_shell_and_four_pierced_posts() -> None:
    shell = 56.0 * 46.0 * 23.0 - 52.0 * 42.0 * 20.0

    assert Build123dModeler(probe_spacing_mm=COARSE_MM).survey(case_with(), BOARD).volume_mm3 == pytest.approx(shell + 4 * POST_RING_MM2 * 5.0, rel=1e-9)


def test_the_thinnest_wall_is_the_thinner_of_the_wall_and_the_floor() -> None:
    # Walls of 2 mm over a floor of 3 mm read the walls. Walls of 4 mm read the floor, once the posts are
    # thick enough that their rings, 3.25 mm here, stand aside.
    assert Build123dModeler(probe_spacing_mm=COARSE_MM).survey(case_with(), BOARD).thinnest_wall_mm == pytest.approx(2.0, abs=1e-6)
    assert Build123dModeler(probe_spacing_mm=COARSE_MM).survey(case_with(wall_mm=4.0, post_diameter_mm=9.0), BOARD).thinnest_wall_mm == pytest.approx(3.0, abs=1e-6)


def test_a_post_s_ring_is_the_thinnest_wall_where_the_shell_is_thicker() -> None:
    # A post of 4 mm around a pilot of 2.5 mm leaves a ring 0.75 mm thick, thinner than any wall. A probe
    # leaves a flat facet of a round face a sixth of the facet's chord off the axis, so it crosses the ring
    # on a slant and reads it a little thick and never thin. With the pilot cut in twenty facets or more,
    # that is under a micrometer, and two are allowed.
    thinnest = Build123dModeler(probe_spacing_mm=COARSE_MM).survey(case_with(post_diameter_mm=4.0), BOARD).thinnest_wall_mm

    assert 0.75 - 1e-6 <= thinnest <= 0.75 + 0.002


def test_a_tray_printed_on_its_floor_overhangs_nowhere() -> None:
    assert Build123dModeler(probe_spacing_mm=COARSE_MM).survey(case_with(), BOARD).overhang_mm2 == 0.0


def test_a_tray_printed_on_its_rim_overhangs_by_the_whole_of_its_cavity_s_floor_plan() -> None:
    # Upside down, everything that faced up inside the cavity hangs over the plate: the floor around
    # the posts, the ring on top of each post and the floor at the bottom of each pilot. Seen from
    # above, those three cover the cavity's floor plan exactly once.
    assert Build123dModeler(probe_spacing_mm=COARSE_MM).survey(case_with(print_up="-z"), BOARD).overhang_mm2 == pytest.approx(52.0 * 42.0, rel=1e-6)


def test_a_face_leaning_less_than_the_limit_is_no_overhang() -> None:
    # The same upside-down tray under a limit no face reaches: a flat ceiling leans 90 degrees, and
    # 89.9 is the steepest limit the design may state, so the ceiling still overhangs. Upright, nothing
    # leans at all, whatever the limit.
    assert Build123dModeler(probe_spacing_mm=COARSE_MM).survey(case_with(print_up="-z", overhang_limit_degrees=89.9), BOARD).overhang_mm2 == pytest.approx(52.0 * 42.0, rel=1e-6)
    assert Build123dModeler(probe_spacing_mm=COARSE_MM).survey(case_with(overhang_limit_degrees=1.0), BOARD).overhang_mm2 == 0.0


def test_the_clearance_is_the_narrowest_gap_between_the_board_and_a_wall() -> None:
    # One millimeter along the length and one along the width, and the gap closes to 0.3 mm when the cavity narrows.
    assert Build123dModeler(probe_spacing_mm=COARSE_MM).survey(case_with(), BOARD).board_clearance_mm == pytest.approx(1.0, abs=1e-6)
    assert Build123dModeler(probe_spacing_mm=COARSE_MM).survey(case_with(inner_width_mm=40.6), BOARD).board_clearance_mm == pytest.approx(0.3, abs=1e-6)


def test_the_pilot_axes_are_found_on_the_solid_where_the_posts_were_built() -> None:
    moved = (*(Point(x_mm=x, y_mm=y) for x, y in HOLES[1:]), Point(x_mm=19.0, y_mm=15.0))

    axes = Build123dModeler(probe_spacing_mm=COARSE_MM).survey(case_with(posts=moved), BOARD).pilot_axes

    assert sorted((round(axis.x_mm, 6), round(axis.y_mm, 6)) for axis in axes) == sorted([*HOLES[1:], (19.0, 15.0)])


def test_the_exported_files_are_the_same_bytes_on_every_cut(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()

    written = Build123dModeler(probe_spacing_mm=COARSE_MM).export(case_with(), first)
    Build123dModeler(probe_spacing_mm=COARSE_MM).export(case_with(), second)

    assert written == ("case.step", "case.stl")
    assert (first / "case.step").read_bytes() == (second / "case.step").read_bytes()
    assert (first / "case.stl").read_bytes() == (second / "case.stl").read_bytes()
    assert (first / "case.stl").stat().st_size > 0
