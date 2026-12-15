from collections.abc import Callable
from pathlib import Path

from loft.domain.schemas.design import Design
from loft.facade.schemas import CaseReport, FilterReport, PackageReport
from loft.facade.translators import (domain_to_facade_case_report,
                                     domain_to_facade_filter_report,
                                     domain_to_facade_parts_list)
from loft.services.measurement import CaseSurveyor, FilterSurveyor


class Bench:

    """

    The public facade over one design and the tools that measure it.


    Usage
    -----
    Consumers obtain a Bench from the BenchBuilder and interact with the
    facade's schemas only. Each surveyor is assembled the first time a
    measure needs it, so a bench asked only about the case never looks for
    the circuit simulator, and each report is taken once and kept, since a
    design does not change under a bench that holds it.
    ```python
    from loft import BenchBuilder

    bench = BenchBuilder().build()
    print(bench.filter_report().cutoff_hz)
    print(bench.case_report().thinnest_wall_mm)
    ```

    """

    def __init__(
        self,
        design: Design,
        filter_surveyor: Callable[[], FilterSurveyor],
        case_surveyor: Callable[[], CaseSurveyor],
    ) -> None:

        """

        Constructor for the Bench class.


        Parameters
        ----------
        design : Design
            The design as its text files state it.

        filter_surveyor : Callable[[], FilterSurveyor]
            Assembles the service measuring the filter, called on first use.

        case_surveyor : Callable[[], CaseSurveyor]
            Assembles the service measuring the case, called on first use.


        Returns
        -------
        None.


        Raises
        ------
        TypeError
            If `design` is not a Design, or `filter_surveyor` or `case_surveyor` is not callable.

        """

        if not isinstance(design, Design):
            raise TypeError(f"design must be a Design. Received: {design} with type {type(design)}")
        if not callable(filter_surveyor):
            raise TypeError(f"filter_surveyor must be callable. Received: {filter_surveyor} with type {type(filter_surveyor)}")
        if not callable(case_surveyor):
            raise TypeError(f"case_surveyor must be callable. Received: {case_surveyor} with type {type(case_surveyor)}")


        self._design = design
        self._assemble_filter_surveyor = filter_surveyor
        self._assemble_case_surveyor = case_surveyor
        self._case_surveyor: CaseSurveyor | None = None
        self._filter_report: FilterReport | None = None
        self._case_report: CaseReport | None = None


    def filter_report(self) -> FilterReport:

        """

        Measures the filter as drawn and across its tolerance corners.


        Parameters
        ----------
        None.


        Returns
        -------
        FilterReport
            Every measure the brief limits on the filter.


        Raises
        ------
        None.

        """

        if self._filter_report is None:
            self._filter_report = domain_to_facade_filter_report(self._assemble_filter_surveyor().measure(self._design.circuit))

        return self._filter_report


    def case_report(self) -> CaseReport:

        """

        Measures the case as drawn and its fit to the board.


        Parameters
        ----------
        None.


        Returns
        -------
        CaseReport
            Every measure the brief limits on the case.


        Raises
        ------
        None.

        """

        if self._case_report is None:
            self._case_report = domain_to_facade_case_report(self._resolve_case_surveyor().measure(self._design.case, self._design.board))

        return self._case_report


    def package(self, folder: Path | str) -> PackageReport:

        """

        Writes what a maker needs to build the design, the parts list and the case's two files.


        Parameters
        ----------
        folder : Path | str
            The folder to write into, created when it does not exist.


        Returns
        -------
        PackageReport
            The folder written into and the files now in it.


        Raises
        ------
        TypeError
            If `folder` is not a Path or a string.

        """

        if not isinstance(folder, (Path, str)):
            raise TypeError(f"folder must be a Path or a string. Received: {folder} with type {type(folder)}")


        target = Path(folder)
        target.mkdir(parents=True, exist_ok=True)
        (target / "parts.csv").write_text(domain_to_facade_parts_list(self._design.circuit), encoding="utf-8", newline="\n")
        written = self._resolve_case_surveyor().modeler.export(self._design.case, target)

        return PackageReport(folder=target.as_posix(), files=("parts.csv", *written))


    def _resolve_case_surveyor(self) -> CaseSurveyor:

        """

        Returns the case surveyor, assembled on the first call and kept.

        """

        if self._case_surveyor is None:
            self._case_surveyor = self._assemble_case_surveyor()

        return self._case_surveyor
