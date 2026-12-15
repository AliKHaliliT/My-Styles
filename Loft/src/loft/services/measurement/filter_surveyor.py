from loft.core.config import BenchConfig
from loft.core.logging import get_logger
from loft.domain.interfaces import ICircuitSimulator
from loft.domain.schemas.circuit import LowPassFilter, Sweep
from loft.domain.schemas.measures import FilterMeasures

logger = get_logger("services.measurement")


class FilterSurveyor:

    """

    A service measuring a filter through one simulation of the drawn circuit and its tolerance corners.


    Usage
    -----
    This class owns what is asked of the simulator and what is read from its
    answer. The drawn circuit and its sixteen corners go to the ICircuitSimulator
    port in one request, so the tool starts once however many circuits it
    answers for, and every measure is derived here from the responses, never
    by the tool.
    ```python
    from loft.services.measurement import FilterSurveyor

    surveyor = FilterSurveyor(simulator, config)
    measures = surveyor.measure(circuit)
    print(measures.cutoff_hz, measures.corner_shift_hz)
    ```

    """

    def __init__(self, simulator: ICircuitSimulator, config: BenchConfig) -> None:

        """

        Constructor for the FilterSurveyor class.


        Parameters
        ----------
        simulator : ICircuitSimulator
            The frequency-domain simulation interface.

        config : BenchConfig
            The immutable measurement configuration.


        Returns
        -------
        None.


        Raises
        ------
        TypeError
            If `simulator` does not implement ICircuitSimulator, or `config` is not a BenchConfig.

        """

        if not isinstance(simulator, ICircuitSimulator):
            raise TypeError(f"simulator must implement ICircuitSimulator. Received: {simulator} with type {type(simulator)}")
        if not isinstance(config, BenchConfig):
            raise TypeError(f"config must be a BenchConfig. Received: {config} with type {type(config)}")


        self.simulator = simulator
        self.config = config


    def measure(self, circuit: LowPassFilter) -> FilterMeasures:

        """

        Measures the filter as drawn and across every corner of its parts' tolerances.


        Parameters
        ----------
        circuit : LowPassFilter
            The filter as its design file states it.


        Returns
        -------
        FilterMeasures
            The cutoff, the passband gain, the peaking, the farthest any corner moves the cutoff, and the gap to the textbook cutoff.


        Raises
        ------
        TypeError
            If `circuit` is not a LowPassFilter.

        """

        if not isinstance(circuit, LowPassFilter):
            raise TypeError(f"circuit must be a LowPassFilter. Received: {circuit} with type {type(circuit)}")


        sweep = Sweep(
            start_hz=self.config.sweep_start_hz,
            stop_hz=self.config.sweep_stop_hz,
            points_per_decade=self.config.sweep_points_per_decade,
        )
        drawn, *corners = self.simulator.respond((circuit, *circuit.corners()), sweep)
        logger.debug(f"Simulated the drawn filter and {len(corners)} corners")

        cutoff_hz = drawn.cutoff_hz()
        textbook_hz = circuit.textbook_cutoff_hz()

        return FilterMeasures(
            cutoff_hz=cutoff_hz,
            passband_gain_db=drawn.passband_gain_db(),
            peaking_db=drawn.peaking_db(),
            corner_shift_hz=max(abs(corner.cutoff_hz() - cutoff_hz) for corner in corners),
            textbook_gap_pct=abs(cutoff_hz - textbook_hz) / textbook_hz * 100,
        )
