import math

from loft.domain.schemas.circuit import LowPassFilter, Sweep

# The amplifier's one pole is a resistor of this value into a capacitor sized for the corner.
_POLE_OHMS = 1000.0


def domain_to_provider_cards(circuit: LowPassFilter, index: int) -> str:

    """

    Convert a Domain LowPassFilter to the ngspice cards of one filter, its nodes numbered by `index`.

    """

    amplifier = circuit.amplifier
    pole_hz = amplifier.gain_bandwidth_hz / amplifier.dc_gain
    pole_farads = 1 / (2 * math.pi * pole_hz * _POLE_OHMS)

    return "\n".join((
        f".subckt amp{index} inp inn out",
        f"rinput inp inn {amplifier.input_ohms!r}",
        f"egain mid 0 inp inn {amplifier.dc_gain!r}",
        f"rpole mid pole {_POLE_OHMS!r}",
        f"cpole pole 0 {pole_farads!r}",
        "ebuf buf 0 pole 0 1",
        f"routput buf out {amplifier.output_ohms!r}",
        ".ends",
        f"r1_{index} in a{index} {circuit.r1.value!r}",
        f"r2_{index} a{index} b{index} {circuit.r2.value!r}",
        f"c1_{index} a{index} out{index} {circuit.c1.value!r}",
        f"c2_{index} b{index} 0 {circuit.c2.value!r}",
        f"x{index} b{index} out{index} out{index} amp{index}",
    ))


def domain_to_provider_deck(circuits: tuple[LowPassFilter, ...], sweep: Sweep, output: str) -> str:

    """

    Convert Domain LowPassFilters and a Sweep to one ngspice deck that writes every filter's gain to `output`.

    """

    gains = " ".join(f"vdb(out{index})" for index in range(len(circuits)))

    return "\n".join((
        "* Low-pass filters driven by one source, the drawn circuit first",
        "vin in 0 dc 0 ac 1",
        *(domain_to_provider_cards(circuit, index) for index, circuit in enumerate(circuits)),
        ".control",
        f"ac dec {sweep.points_per_decade} {sweep.start_hz!r} {sweep.stop_hz!r}",
        f"wrdata {output} {gains}",
        "quit",
        ".endc",
        ".end",
        "",
    ))
