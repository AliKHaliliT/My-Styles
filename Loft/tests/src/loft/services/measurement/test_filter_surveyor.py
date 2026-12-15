import math

import pytest

from loft.core.config import BenchConfig
from loft.domain.schemas.circuit import (Amplifier, FrequencyResponse,
                                         LowPassFilter, Part, ResponsePoint,
                                         Sweep)
from loft.services.measurement import FilterSurveyor

# The simulator is the one port that reaches outside in production, so it is stood in for here by
# a hand-written fake against its interface. The fake answers every filter with a first-order
# response whose corner follows the first resistor and the first capacitor alone, which gives the
# suite a corner it can derive by hand for the drawn circuit and for each of its extremes.


def corner_of(circuit: LowPassFilter) -> float:
    return 1 / (2 * math.pi * circuit.r1.value * circuit.c1.value)


class FirstOrderSimulator:

    def __init__(self) -> None:
        self.requests: list[tuple[tuple[LowPassFilter, ...], Sweep]] = []

    def respond(self, circuits: tuple[LowPassFilter, ...], sweep: Sweep) -> tuple[FrequencyResponse, ...]:
        self.requests.append((circuits, sweep))
        decades = math.log10(sweep.stop_hz / sweep.start_hz)
        frequencies = [sweep.start_hz * 10 ** (step / sweep.points_per_decade) for step in range(round(decades * sweep.points_per_decade) + 1)]
        return tuple(
            FrequencyResponse(points=tuple(
                ResponsePoint(frequency_hz=frequency, gain_db=-10 * math.log10(1 + (frequency / corner_of(circuit)) ** 2))
                for frequency in frequencies
            ))
            for circuit in circuits
        )


CIRCUIT = LowPassFilter(
    r1=Part(value=10e3, tolerance=0.01),
    r2=Part(value=10e3, tolerance=0.01),
    c1=Part(value=20e-9, tolerance=0.05),
    c2=Part(value=10e-9, tolerance=0.05),
    amplifier=Amplifier(dc_gain=1e5, gain_bandwidth_hz=1e6, input_ohms=1e12, output_ohms=50.0),
)
DRAWN_CORNER = 1 / (2 * math.pi * 10e3 * 20e-9)


def test_the_drawn_circuit_and_its_corners_go_to_the_simulator_in_one_request() -> None:
    simulator = FirstOrderSimulator()

    FilterSurveyor(simulator, BenchConfig()).measure(CIRCUIT)

    assert len(simulator.requests) == 1
    circuits, _ = simulator.requests[0]
    assert circuits[0] == CIRCUIT
    assert len(circuits) == 17


def test_the_sweep_asked_for_is_the_configured_one() -> None:
    simulator = FirstOrderSimulator()

    FilterSurveyor(simulator, BenchConfig(sweep_start_hz=20.0, sweep_stop_hz=200_000.0, sweep_points_per_decade=50)).measure(CIRCUIT)

    assert simulator.requests[0][1] == Sweep(start_hz=20.0, stop_hz=200_000.0, points_per_decade=50)


def test_the_cutoff_measured_is_the_drawn_circuit_s_and_not_a_corner_s() -> None:
    measures = FilterSurveyor(FirstOrderSimulator(), BenchConfig()).measure(CIRCUIT)

    assert measures.cutoff_hz == pytest.approx(DRAWN_CORNER, rel=1e-3)
    assert measures.passband_gain_db == pytest.approx(0.0, abs=1e-3)
    assert measures.peaking_db == 0.0


def test_the_corner_shift_is_the_farthest_any_corner_moves_the_cutoff() -> None:
    # The fake's corner rises most where both parts sit at their low ends, by 1 / (0.99 * 0.95), and
    # that rise is larger than the fall at the high ends, so it is the shift.
    measures = FilterSurveyor(FirstOrderSimulator(), BenchConfig()).measure(CIRCUIT)

    assert measures.corner_shift_hz == pytest.approx(DRAWN_CORNER * (1 / (0.99 * 0.95) - 1), rel=1e-2)


def test_the_textbook_gap_is_measured_against_the_closed_form_and_not_the_simulation() -> None:
    measures = FilterSurveyor(FirstOrderSimulator(), BenchConfig()).measure(CIRCUIT)

    textbook = CIRCUIT.textbook_cutoff_hz()
    assert measures.textbook_gap_pct == pytest.approx(abs(DRAWN_CORNER - textbook) / textbook * 100, rel=1e-2)
    assert measures.textbook_gap_pct > 1.0


def test_a_simulator_that_is_no_simulator_is_refused_at_wiring() -> None:
    with pytest.raises(TypeError):
        FilterSurveyor(object(), BenchConfig())  # type: ignore[arg-type]
