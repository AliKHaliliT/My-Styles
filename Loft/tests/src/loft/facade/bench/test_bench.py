from pathlib import Path

import pytest

from loft import BenchBuilder
from loft.domain.exceptions import ToolMissingError
from loft.domain.schemas.circuit import (FrequencyResponse, LowPassFilter,
                                         ResponsePoint, Sweep)
from loft.domain.schemas.enclosure import Board, Case, Point, SolidSurvey

# The bench is assembled through its builder, as a consumer assembles it, with the two ports that
# reach outside stood in for by hand-written fakes that count what is asked of them.

DESIGN = {
    "filter.toml": (
        "r1 = { value = 11.0e3, tolerance = 0.01 }\nr2 = { value = 11.0e3, tolerance = 0.01 }\n"
        "c1 = { value = 22e-9, tolerance = 0.05 }\nc2 = { value = 10e-9, tolerance = 0.05 }\n"
        "[amplifier]\ndc_gain = 1.0e5\ngain_bandwidth_hz = 1.0e6\ninput_ohms = 1.0e12\noutput_ohms = 50.0\n"
    ),
    "board.toml": "length_mm = 50.0\nwidth_mm = 40.0\nthickness_mm = 1.6\nhole_diameter_mm = 3.2\nholes = [{ x_mm = 21.0, y_mm = 16.0 }]\n",
    "case.toml": (
        "inner_length_mm = 52.0\ninner_width_mm = 42.0\ninner_height_mm = 20.0\nwall_mm = 2.0\nfloor_mm = 2.0\n"
        "post_diameter_mm = 7.0\npost_height_mm = 5.0\npilot_diameter_mm = 2.5\nposts = [{ x_mm = 21.0, y_mm = 16.0 }]\n"
        'print_up = "+z"\noverhang_limit_degrees = 45.0\ndensity_g_per_cm3 = 1.0\n'
    ),
}


class CountingSimulator:

    def __init__(self) -> None:
        self.requests = 0

    def respond(self, circuits: tuple[LowPassFilter, ...], sweep: Sweep) -> tuple[FrequencyResponse, ...]:
        self.requests += 1
        falling = FrequencyResponse(points=(ResponsePoint(frequency_hz=10.0, gain_db=0.0), ResponsePoint(frequency_hz=1000.0, gain_db=-40.0)))
        return tuple(falling for _ in circuits)


class CountingModeler:

    def __init__(self) -> None:
        self.surveys = 0

    def survey(self, case: Case, board: Board) -> SolidSurvey:
        self.surveys += 1
        return SolidSurvey(volume_mm3=2000.0, thinnest_wall_mm=2.0, overhang_mm2=0.0, board_clearance_mm=1.0, pilot_axes=(Point(x_mm=21.0, y_mm=16.0),))

    def export(self, case: Case, folder: Path) -> tuple[str, ...]:
        (folder / "case.step").write_text("a solid", encoding="utf-8")
        return ("case.step",)


def project_in(folder: Path, commands: str = '["a-simulator-nobody-installed"]') -> BenchBuilder:
    design = folder / "design"
    design.mkdir()
    for name, text in DESIGN.items():
        (design / name).write_text(text, encoding="utf-8")
    (folder / "tools.toml").write_text(f'[[tool]]\nname = "ngspice"\ncommands = {commands}\n', encoding="utf-8")
    return BenchBuilder().with_design_folder(design).with_tools_file(folder / "tools.toml")


def test_each_report_is_measured_once_and_kept(tmp_path: Path) -> None:
    simulator, modeler = CountingSimulator(), CountingModeler()
    bench = project_in(tmp_path).with_simulator(simulator).with_modeler(modeler).build()

    assert bench.filter_report() is bench.filter_report()
    assert bench.case_report() is bench.case_report()
    assert (simulator.requests, modeler.surveys) == (1, 1)


def test_the_reports_carry_what_the_ports_measured(tmp_path: Path) -> None:
    bench = project_in(tmp_path).with_simulator(CountingSimulator()).with_modeler(CountingModeler()).build()

    # Two cubic centimeters at a density of one, and a hole that sits on its axis.
    assert (bench.case_report().mass_g, bench.case_report().post_offset_mm, bench.case_report().thinnest_wall_mm) == (2.0, 0.0, 2.0)
    assert bench.filter_report().passband_gain_db == 0.0


def test_a_missing_simulator_stops_the_filter_s_measures_and_not_the_case_s(tmp_path: Path) -> None:
    # The ledger names a program nobody installed, and no simulator was injected. The case is still
    # measured, because a default tool is looked for only when a measure first needs it.
    bench = project_in(tmp_path).with_modeler(CountingModeler()).build()

    assert bench.case_report().board_clearance_mm == 1.0
    with pytest.raises(ToolMissingError):
        bench.filter_report()


def test_the_package_holds_the_parts_list_and_what_the_modeler_wrote(tmp_path: Path) -> None:
    bench = project_in(tmp_path).with_simulator(CountingSimulator()).with_modeler(CountingModeler()).build()

    report = bench.package(tmp_path / "out" / "package")

    assert report.files == ("parts.csv", "case.step")
    assert (tmp_path / "out" / "package" / "case.step").read_text(encoding="utf-8") == "a solid"
    assert (tmp_path / "out" / "package" / "parts.csv").read_text(encoding="utf-8").splitlines()[1] == "R1,resistor,11000.0,ohm,1.0"


def test_a_port_that_does_not_fit_is_refused_at_wiring(tmp_path: Path) -> None:
    with pytest.raises(TypeError):
        project_in(tmp_path).with_simulator(CountingModeler())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        BenchBuilder().with_modeler(CountingSimulator())  # type: ignore[arg-type]
