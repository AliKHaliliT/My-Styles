from pathlib import Path

import build123d as bd

from loft.adapters.modelers.build123d.domain_to_provider import (
    domain_to_provider_board, domain_to_provider_shell,
    domain_to_provider_solid)
from loft.adapters.modelers.build123d.provider_to_domain import (
    provider_to_domain_facets, provider_to_domain_overhang_mm2,
    provider_to_domain_pilot_axes, provider_to_domain_thinnest_wall_mm)
from loft.domain.exceptions import ToolFailedError
from loft.domain.schemas.enclosure import Board, Case, SolidSurvey

# A file that carries the clock differs on every cut, so the exchange file is stamped with one fixed
# moment and the manifest of a release is what dates it.
_STAMP = "1970-01-01T00:00:00"


class Build123dModeler:

    """

    An ISolidModeler adapter building the case with build123d and measuring it on the solid.


    Usage
    -----
    This adapter is the seam where a CAD kernel plugs into the bench. It
    requires the 'cad' extra, and the builder imports it only when no other
    modeler was injected, so the package stays importable without the kernel.
    Every number it reports is taken from the built solid, never from the
    parameters the solid was built from, so a survey can disagree with the
    design file it started from.
    ```python
    from loft.adapters.modelers.build123d import Build123dModeler

    modeler = Build123dModeler()
    survey = modeler.survey(case, board)
    print(survey.thinnest_wall_mm, survey.overhang_mm2)
    ```

    """

    def __init__(self, mesh_tolerance_mm: float = 0.05, probe_spacing_mm: float = 8.0) -> None:

        """

        Constructor for the Build123dModeler class.


        Parameters
        ----------
        mesh_tolerance_mm : float, optional
            How far a surface triangle may stand off the surface it approximates.

        probe_spacing_mm : float, optional
            The longest edge of a surface triangle a wall is probed under.


        Returns
        -------
        None.


        Raises
        ------
        ValueError
            If `mesh_tolerance_mm` or `probe_spacing_mm` is not a positive number.

        """

        for name, value in (("mesh_tolerance_mm", mesh_tolerance_mm), ("probe_spacing_mm", probe_spacing_mm)):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                raise ValueError(f"{name} must be a positive number. Received: {value} with type {type(value)}")


        self.mesh_tolerance_mm = float(mesh_tolerance_mm)
        self.probe_spacing_mm = float(probe_spacing_mm)


    def survey(self, case: Case, board: Board) -> SolidSurvey:

        """

        Builds the case and the board as solids and measures the case on them.


        Parameters
        ----------
        case : Case
            The case to build.

        board : Board
            The board the case must hold, built resting on the posts.


        Returns
        -------
        SolidSurvey
            The volume, the thinnest wall, the overhanging area, the clearance around the board and the pilot axes.


        Raises
        ------
        TypeError
            If `case` is not a Case, or `board` is not a Board.

        ToolFailedError
            If the kernel cannot build or measure the solid.

        """

        if not isinstance(case, Case):
            raise TypeError(f"case must be a Case. Received: {case} with type {type(case)}")
        if not isinstance(board, Board):
            raise TypeError(f"board must be a Board. Received: {board} with type {type(board)}")


        try:
            solid = domain_to_provider_solid(case)
            facets = provider_to_domain_facets(solid, self.mesh_tolerance_mm, self.probe_spacing_mm)

            return SolidSurvey(
                volume_mm3=solid.volume,
                thinnest_wall_mm=provider_to_domain_thinnest_wall_mm(solid, facets),
                overhang_mm2=provider_to_domain_overhang_mm2(facets, case.print_up, case.overhang_limit_degrees),
                board_clearance_mm=domain_to_provider_board(case, board).distance_to(domain_to_provider_shell(case)),
                pilot_axes=provider_to_domain_pilot_axes(solid, case.pilot_diameter_mm),
            )
        except ToolFailedError:
            raise
        except Exception as error:
            raise ToolFailedError(f"The kernel could not build or measure the case: {error}") from error


    def export(self, case: Case, folder: Path) -> tuple[str, ...]:

        """

        Builds the case and writes it as an exchange file and a print file.


        Parameters
        ----------
        case : Case
            The case to build.

        folder : Path
            The existing folder the two files are written into.


        Returns
        -------
        written : tuple[str, ...]
            The names of the files written, the STEP file and the STL file.


        Raises
        ------
        TypeError
            If `case` is not a Case, or `folder` is not a Path.

        ToolFailedError
            If the kernel cannot build the solid or write a file.

        """

        if not isinstance(case, Case):
            raise TypeError(f"case must be a Case. Received: {case} with type {type(case)}")
        if not isinstance(folder, Path):
            raise TypeError(f"folder must be a Path. Received: {folder} with type {type(folder)}")


        try:
            solid = domain_to_provider_solid(case)
            written = (
                bd.export_step(solid, folder / "case.step", timestamp=_STAMP)
                and bd.export_stl(solid, folder / "case.stl", tolerance=self.mesh_tolerance_mm)
            )
        except Exception as error:
            raise ToolFailedError(f"The kernel could not write the case: {error}") from error

        if not written:
            raise ToolFailedError(f"The kernel reported a failed write into '{folder}'")

        return ("case.step", "case.stl")
