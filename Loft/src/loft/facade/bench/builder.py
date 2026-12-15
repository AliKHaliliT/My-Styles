from pathlib import Path

from loft.adapters.simulators.ngspice import NgspiceSimulator
from loft.adapters.sources.toml import find_program, read_design
from loft.core.config import BenchConfig
from loft.domain.exceptions import ToolMissingError
from loft.domain.interfaces import ICircuitSimulator, ISolidModeler
from loft.facade.bench.bench import Bench
from loft.services.measurement import CaseSurveyor, FilterSurveyor


def _default_simulator(tools_file: Path, config: BenchConfig) -> ICircuitSimulator:

    """

    Returns the ngspice adapter, run from wherever the tools ledger's commands are found.

    """

    return NgspiceSimulator(find_program(tools_file, "ngspice"), config.tool_timeout_seconds)


def _default_modeler(config: BenchConfig) -> ISolidModeler:

    """

    Returns the build123d adapter, imported only here so the package imports without the kernel.

    """

    try:
        from loft.adapters.modelers.build123d import Build123dModeler
    except ImportError as error:
        raise ToolMissingError("The case is built with build123d, which is not installed. Install it with: pip install loft[cad]") from error

    return Build123dModeler(config.mesh_tolerance_mm, config.probe_spacing_mm)


class BenchBuilder:

    """

    A guarded fluent builder assembling a Bench from a design folder and its ports.


    Usage
    -----
    Every injected implementation is validated against its Protocol at wiring
    time, so a misconfigured bench fails at build, not mid-measure. Anything
    not provided falls back to the defaults: the design in `design`, the
    tools ledger in `tools.toml`, the NgspiceSimulator, the Build123dModeler,
    and a default BenchConfig. A default tool is looked for only when a
    measure first needs it. Another program is swapped in by injecting an
    adapter that satisfies the same port.
    ```python
    from loft import BenchBuilder

    bench = (
        BenchBuilder()
        .with_design_folder("design")
        .with_simulator(YourSimulator())
        .build()
    )
    ```

    """

    def __init__(self) -> None:

        """

        Constructor for the BenchBuilder class.


        Parameters
        ----------
        None.


        Returns
        -------
        None.


        Raises
        ------
        None.

        """

        self._design_folder: Path = Path("design")
        self._tools_file: Path = Path("tools.toml")
        self._simulator: ICircuitSimulator | None = None
        self._modeler: ISolidModeler | None = None
        self._config: BenchConfig | None = None


    def with_design_folder(self, folder: Path | str) -> BenchBuilder:

        """

        Names the folder the design's text files are read from.


        Parameters
        ----------
        folder : Path | str
            The folder holding the design files.


        Returns
        -------
        BenchBuilder
            The builder, for chaining.


        Raises
        ------
        TypeError
            If `folder` is not a Path or a string.

        """

        if not isinstance(folder, (Path, str)):
            raise TypeError(f"folder must be a Path or a string. Received: {folder} with type {type(folder)}")


        self._design_folder = Path(folder)
        return self


    def with_tools_file(self, tools_file: Path | str) -> BenchBuilder:

        """

        Names the tools ledger the default programs are found through.


        Parameters
        ----------
        tools_file : Path | str
            The tools ledger.


        Returns
        -------
        BenchBuilder
            The builder, for chaining.


        Raises
        ------
        TypeError
            If `tools_file` is not a Path or a string.

        """

        if not isinstance(tools_file, (Path, str)):
            raise TypeError(f"tools_file must be a Path or a string. Received: {tools_file} with type {type(tools_file)}")


        self._tools_file = Path(tools_file)
        return self


    def with_simulator(self, simulator: ICircuitSimulator) -> BenchBuilder:

        """

        Injects the circuit simulation implementation.


        Parameters
        ----------
        simulator : ICircuitSimulator
            The simulator implementation to use.


        Returns
        -------
        BenchBuilder
            The builder, for chaining.


        Raises
        ------
        TypeError
            If `simulator` does not implement ICircuitSimulator.

        """

        if not isinstance(simulator, ICircuitSimulator):
            raise TypeError(f"simulator must implement ICircuitSimulator. Received: {simulator} with type {type(simulator)}")


        self._simulator = simulator
        return self


    def with_modeler(self, modeler: ISolidModeler) -> BenchBuilder:

        """

        Injects the solid modeling implementation.


        Parameters
        ----------
        modeler : ISolidModeler
            The modeler implementation to use.


        Returns
        -------
        BenchBuilder
            The builder, for chaining.


        Raises
        ------
        TypeError
            If `modeler` does not implement ISolidModeler.

        """

        if not isinstance(modeler, ISolidModeler):
            raise TypeError(f"modeler must implement ISolidModeler. Received: {modeler} with type {type(modeler)}")


        self._modeler = modeler
        return self


    def with_config(self, config: BenchConfig) -> BenchBuilder:

        """

        Injects the measurement configuration.


        Parameters
        ----------
        config : BenchConfig
            The immutable configuration to use.


        Returns
        -------
        BenchBuilder
            The builder, for chaining.


        Raises
        ------
        TypeError
            If `config` is not a BenchConfig.

        """

        if not isinstance(config, BenchConfig):
            raise TypeError(f"config must be a BenchConfig. Received: {config} with type {type(config)}")


        self._config = config
        return self


    def build(self) -> Bench:

        """

        Reads the design and assembles the Bench from the collected parts and defaults.


        Parameters
        ----------
        None.


        Returns
        -------
        Bench
            The ready-to-measure bench facade.


        Raises
        ------
        None.

        """

        config = self._config if self._config is not None else BenchConfig()
        simulator, modeler, tools_file = self._simulator, self._modeler, self._tools_file

        return Bench(
            read_design(self._design_folder),
            lambda: FilterSurveyor(simulator if simulator is not None else _default_simulator(tools_file, config), config),
            lambda: CaseSurveyor(modeler if modeler is not None else _default_modeler(config)),
        )
