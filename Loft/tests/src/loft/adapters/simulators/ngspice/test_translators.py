import math

import pytest

from loft.adapters.simulators.ngspice.domain_to_provider import (
    domain_to_provider_cards, domain_to_provider_deck)
from loft.adapters.simulators.ngspice.provider_to_domain import \
    provider_to_domain_responses
from loft.domain.exceptions import ToolFailedError
from loft.domain.schemas.circuit import Amplifier, LowPassFilter, Part, Sweep

CIRCUIT = LowPassFilter(
    r1=Part(value=11e3, tolerance=0.01),
    r2=Part(value=12e3, tolerance=0.01),
    c1=Part(value=22e-9, tolerance=0.05),
    c2=Part(value=10e-9, tolerance=0.05),
    amplifier=Amplifier(dc_gain=1e5, gain_bandwidth_hz=1e6, input_ohms=1e12, output_ohms=50.0),
)


def cards_of(circuit: LowPassFilter, index: int) -> dict[str, list[str]]:
    return {line.split()[0]: line.split()[1:] for line in domain_to_provider_cards(circuit, index).splitlines()}


def test_each_part_is_wired_between_the_nodes_of_a_sallen_key_stage() -> None:
    cards = cards_of(CIRCUIT, 3)

    assert cards["r1_3"] == ["in", "a3", "11000.0"]
    assert cards["r2_3"] == ["a3", "b3", "12000.0"]
    assert cards["c1_3"] == ["a3", "out3", "2.2e-08"]
    assert cards["c2_3"] == ["b3", "0", "1e-08"]
    # The amplifier follows its own output: the positive input at the second node, the negative at the output.
    assert cards["x3"] == ["b3", "out3", "out3", "amp3"]


def test_the_amplifier_s_pole_sits_where_its_gain_bandwidth_puts_it() -> None:
    # A gain of 1e5 with a gain bandwidth of 1 MHz turns over at 10 Hz, behind the 1 kilohm resistor.
    cards = cards_of(CIRCUIT, 0)

    assert float(cards["cpole"][2]) == pytest.approx(1 / (2 * math.pi * 10.0 * 1000.0))
    assert cards["egain"][-1] == "100000.0"
    assert cards["routput"][-1] == "50.0"
    assert cards["rinput"][-1] == "1000000000000.0"


def test_a_deck_asks_for_every_filter_s_gain_in_the_order_given() -> None:
    deck = domain_to_provider_deck((CIRCUIT, CIRCUIT, CIRCUIT), Sweep(start_hz=10.0, stop_hz=1e6, points_per_decade=100), "gains.txt")

    assert "ac dec 100 10.0 1000000.0" in deck.splitlines()
    assert "wrdata gains.txt vdb(out0) vdb(out1) vdb(out2)" in deck.splitlines()
    assert deck.splitlines()[-1] == ".end"


def test_a_table_is_read_as_one_response_for_each_filter() -> None:
    table = " 1.0e+01 -0.5  1.0e+01 -1.5 \n 1.0e+02 -3.0  1.0e+02 -6.0 \n"

    first, second = provider_to_domain_responses(table, 2)

    assert [(point.frequency_hz, point.gain_db) for point in first.points] == [(10.0, -0.5), (100.0, -3.0)]
    assert [(point.frequency_hz, point.gain_db) for point in second.points] == [(10.0, -1.5), (100.0, -6.0)]


@pytest.mark.parametrize("table", [
    " 1.0e+01 -0.5 \n 1.0e+02 -3.0 \n",
    " 1.0e+01 -0.5  1.0e+01 oops \n 1.0e+02 -3.0  1.0e+02 -6.0 \n",
    " 1.0e+01 -0.5  1.0e+01 -1.5 \n",
    "",
])
def test_a_table_that_is_not_the_one_asked_for_is_a_failed_tool(table: str) -> None:
    with pytest.raises(ToolFailedError):
        provider_to_domain_responses(table, 2)
