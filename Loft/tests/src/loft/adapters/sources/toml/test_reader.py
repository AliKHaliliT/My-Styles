import sys
from pathlib import Path

import pytest

from loft.adapters.sources.toml import find_program, read_design
from loft.domain.exceptions import DesignError, ToolMissingError

FILTER = """
r1 = { value = 11.0e3, tolerance = 0.01 }
r2 = { value = 12.0e3, tolerance = 0.01 }
c1 = { value = 22e-9, tolerance = 0.05 }
c2 = { value = 10e-9, tolerance = 0.05 }

[amplifier]
dc_gain = 1.0e5
gain_bandwidth_hz = 1.0e6
input_ohms = 1.0e12
output_ohms = 50.0
"""
BOARD = """
length_mm = 50.0
width_mm = 40.0
thickness_mm = 1.6
hole_diameter_mm = 3.2
holes = [{ x_mm = 21.0, y_mm = 16.0 }]
"""
CASE = """
inner_length_mm = 52.0
inner_width_mm = 42.0
inner_height_mm = 20.0
wall_mm = 2.0
floor_mm = 2.0
post_diameter_mm = 7.0
post_height_mm = 5.0
pilot_diameter_mm = 2.5
posts = [{ x_mm = 21.0, y_mm = 16.0 }]
print_up = "+z"
overhang_limit_degrees = 45.0
density_g_per_cm3 = 1.24
"""


def design_in(folder: Path, **replaced: str) -> Path:
    for name, text in {"filter.toml": FILTER, "board.toml": BOARD, "case.toml": CASE, **replaced}.items():
        (folder / name).write_text(text, encoding="utf-8")
    return folder


def test_the_design_read_is_what_the_three_files_state(tmp_path: Path) -> None:
    design = read_design(design_in(tmp_path))

    assert (design.circuit.r2.value, design.circuit.c1.tolerance, design.circuit.amplifier.output_ohms) == (12e3, 0.05, 50.0)
    assert (design.board.thickness_mm, design.board.holes[0].y_mm) == (1.6, 16.0)
    assert (design.case.wall_mm, design.case.print_up, design.case.posts[0].x_mm) == (2.0, "+z", 21.0)


def test_a_missing_file_is_a_design_error_that_names_it(tmp_path: Path) -> None:
    design_in(tmp_path)
    (tmp_path / "case.toml").unlink()

    with pytest.raises(DesignError, match="case.toml"):
        read_design(tmp_path)


@pytest.mark.parametrize("replaced", [
    {"case.toml": CASE.replace("wall_mm = 2.0", "wall_mm = -2.0")},
    {"case.toml": CASE.replace('print_up = "+z"', 'print_up = "sideways"')},
    {"filter.toml": FILTER.replace("tolerance = 0.05 }\nc2", "tolerance = 1.5 }\nc2")},
    {"board.toml": BOARD.replace("holes = [{ x_mm = 21.0, y_mm = 16.0 }]", "holes = []")},
    {"board.toml": "length_mm = "},
])
def test_a_design_that_cannot_exist_is_a_design_error(tmp_path: Path, replaced: dict[str, str]) -> None:
    with pytest.raises(DesignError):
        read_design(design_in(tmp_path, **replaced))


def tools_in(folder: Path, commands: list[str]) -> Path:
    listed = ", ".join(f"'{command}'" for command in commands)
    ledger = folder / "tools.toml"
    ledger.write_text(f'[[tool]]\nname = "simulator"\ncommands = [{listed}]\n', encoding="utf-8")
    return ledger


def test_the_first_command_found_on_this_machine_is_the_program(tmp_path: Path) -> None:
    ledger = tools_in(tmp_path, ["a-program-nobody-installed", sys.executable, "another-nobody-installed"])

    assert Path(find_program(ledger, "simulator")) == Path(sys.executable)


def test_a_tool_whose_commands_are_all_absent_is_missing(tmp_path: Path) -> None:
    with pytest.raises(ToolMissingError):
        find_program(tools_in(tmp_path, ["a-program-nobody-installed"]), "simulator")


def test_a_tool_the_ledger_does_not_name_is_a_design_error(tmp_path: Path) -> None:
    with pytest.raises(DesignError):
        find_program(tools_in(tmp_path, [sys.executable]), "modeler")
