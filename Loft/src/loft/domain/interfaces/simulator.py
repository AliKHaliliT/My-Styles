from typing import Protocol, runtime_checkable

from loft.domain.schemas.circuit import FrequencyResponse, LowPassFilter, Sweep


@runtime_checkable
class ICircuitSimulator(Protocol):

    """

    Interface defining the simulation of a filter's gain over frequency.

    """

    def respond(self, circuits: tuple[LowPassFilter, ...], sweep: Sweep) -> tuple[FrequencyResponse, ...]: ...
