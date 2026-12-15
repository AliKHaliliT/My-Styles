import sys

import pytest

from loft.adapters.simulators.ngspice import NgspiceSimulator
from loft.domain.exceptions import ToolFailedError, ToolMissingError
from loft.domain.schemas.circuit import Amplifier, LowPassFilter, Part, Sweep

# The adapter's two failure paths are met with real processes and no simulator: a name nothing
# answers to, and a program that runs and exits with an error. What a real simulator answers is
# the design checks' to show, under tests/design, where the tool itself is run.

CIRCUIT = LowPassFilter(
    r1=Part(value=11e3, tolerance=0.01),
    r2=Part(value=11e3, tolerance=0.01),
    c1=Part(value=22e-9, tolerance=0.05),
    c2=Part(value=10e-9, tolerance=0.05),
    amplifier=Amplifier(dc_gain=1e5, gain_bandwidth_hz=1e6, input_ohms=1e12, output_ohms=50.0),
)
SWEEP = Sweep(start_hz=10.0, stop_hz=1e6, points_per_decade=10)


def test_a_program_that_is_not_installed_is_a_missing_tool() -> None:
    with pytest.raises(ToolMissingError):
        NgspiceSimulator(executable="a-simulator-nobody-installed").respond((CIRCUIT,), SWEEP)


def test_a_program_that_exits_with_an_error_is_a_failed_tool() -> None:
    # The interpreter stands in for a simulator that chokes on the deck: it reads the deck as its own
    # language, fails, and writes no table.
    with pytest.raises(ToolFailedError):
        NgspiceSimulator(executable=sys.executable).respond((CIRCUIT,), SWEEP)


@pytest.mark.parametrize("circuits", [(), [CIRCUIT], (CIRCUIT, "not a filter")])
def test_anything_but_a_tuple_of_filters_is_refused_before_the_program_runs(circuits: object) -> None:
    with pytest.raises(TypeError):
        NgspiceSimulator(executable="a-simulator-nobody-installed").respond(circuits, SWEEP)  # type: ignore[arg-type]
