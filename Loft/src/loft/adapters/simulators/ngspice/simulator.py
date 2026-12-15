import subprocess
import tempfile
from pathlib import Path

from loft.adapters.simulators.ngspice.domain_to_provider import \
    domain_to_provider_deck
from loft.adapters.simulators.ngspice.provider_to_domain import \
    provider_to_domain_responses
from loft.domain.exceptions import ToolFailedError, ToolMissingError
from loft.domain.schemas.circuit import FrequencyResponse, LowPassFilter, Sweep

_OUTPUT = "gains.txt"


class NgspiceSimulator:

    """

    An ICircuitSimulator adapter running ngspice in batch mode.


    Usage
    -----
    This adapter is the seam where a circuit simulator plugs into the bench.
    It writes one deck for every filter it is asked about, runs the program
    once in a scratch folder, and reads the gains back from the table the
    deck asks for. The program is named by the caller, never searched for
    here, so the tools ledger stays the one place a tool is chosen.
    ```python
    from loft.adapters.simulators.ngspice import NgspiceSimulator

    simulator = NgspiceSimulator(executable="ngspice")
    (response,) = simulator.respond((circuit,), sweep)
    print(response.cutoff_hz())
    ```

    """

    def __init__(self, executable: str, timeout_seconds: float = 60.0) -> None:

        """

        Constructor for the NgspiceSimulator class.


        Parameters
        ----------
        executable : str
            The program to run, a name on the search path or a full path.

        timeout_seconds : float, optional
            The wall-clock budget for one run of the program.


        Returns
        -------
        None.


        Raises
        ------
        ValueError
            If `executable` is not a non-empty string, or `timeout_seconds` is not a positive number.

        """

        if not isinstance(executable, str) or not executable.strip():
            raise ValueError(f"executable must be a non-empty string. Received: {executable} with type {type(executable)}")
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)) or timeout_seconds <= 0:
            raise ValueError(f"timeout_seconds must be a positive number. Received: {timeout_seconds} with type {type(timeout_seconds)}")


        self.executable = executable
        self.timeout_seconds = float(timeout_seconds)


    def respond(self, circuits: tuple[LowPassFilter, ...], sweep: Sweep) -> tuple[FrequencyResponse, ...]:

        """

        Simulates the gain of every given filter over the sweep in one run of the program.


        Parameters
        ----------
        circuits : tuple[LowPassFilter, ...]
            The filters to simulate, answered in the order given.

        sweep : Sweep
            The frequencies to simulate at.


        Returns
        -------
        tuple[FrequencyResponse, ...]
            One response for each filter, in the order given.


        Raises
        ------
        TypeError
            If `circuits` is not a non-empty tuple of LowPassFilters, or `sweep` is not a Sweep.

        ToolMissingError
            If the program is not installed where `executable` names it.

        ToolFailedError
            If the program runs out of time, exits with an error, or writes no table.

        """

        if not isinstance(circuits, tuple) or not circuits or not all(isinstance(circuit, LowPassFilter) for circuit in circuits):
            raise TypeError(f"circuits must be a non-empty tuple of LowPassFilters. Received: {circuits} with type {type(circuits)}")
        if not isinstance(sweep, Sweep):
            raise TypeError(f"sweep must be a Sweep. Received: {sweep} with type {type(sweep)}")


        with tempfile.TemporaryDirectory(prefix="loft-ngspice-") as scratch:
            deck = Path(scratch) / "deck.cir"
            deck.write_text(domain_to_provider_deck(circuits, sweep, _OUTPUT), encoding="utf-8")

            try:
                # The program is the one the caller named from the tools ledger, run on a deck this adapter wrote.
                done = subprocess.run(  # noqa: S603
                    [self.executable, "-b", deck.name],
                    cwd=scratch,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self.timeout_seconds,
                    check=False,
                )
            except FileNotFoundError as error:
                raise ToolMissingError(f"The simulator is not installed where it was named: '{self.executable}'") from error
            except subprocess.TimeoutExpired as error:
                raise ToolFailedError(f"The simulator did not finish within {self.timeout_seconds} seconds") from error

            table = Path(scratch) / _OUTPUT
            if done.returncode != 0 or not table.is_file():
                raise ToolFailedError(f"The simulator exited with status {done.returncode} and wrote {'a' if table.is_file() else 'no'} table: {done.stderr.strip()[-400:]}")

            return provider_to_domain_responses(table.read_text(encoding="utf-8", errors="replace"), len(circuits))
