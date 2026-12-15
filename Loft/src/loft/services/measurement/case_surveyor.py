from loft.core.logging import get_logger
from loft.domain.interfaces import ISolidModeler
from loft.domain.schemas.enclosure import Board, Case
from loft.domain.schemas.measures import CaseMeasures

logger = get_logger("services.measurement")


class CaseSurveyor:

    """

    A service measuring a case and its fit to the board on the solid a modeler builds.


    Usage
    -----
    This class asks the ISolidModeler port for one survey of the built solid
    and derives from it what the port does not report, the mass from the
    volume and how far the board's holes sit from the posts. The holes come
    from the board's file and the post axes from the solid, so the two halves
    of the design are compared where they meet and neither is trusted to
    describe the other.
    ```python
    from loft.services.measurement import CaseSurveyor

    surveyor = CaseSurveyor(modeler)
    measures = surveyor.measure(case, board)
    print(measures.thinnest_wall_mm, measures.post_offset_mm)
    ```

    """

    def __init__(self, modeler: ISolidModeler) -> None:

        """

        Constructor for the CaseSurveyor class.


        Parameters
        ----------
        modeler : ISolidModeler
            The solid modeling interface.


        Returns
        -------
        None.


        Raises
        ------
        TypeError
            If `modeler` does not implement ISolidModeler.

        """

        if not isinstance(modeler, ISolidModeler):
            raise TypeError(f"modeler must implement ISolidModeler. Received: {modeler} with type {type(modeler)}")


        self.modeler = modeler


    def measure(self, case: Case, board: Board) -> CaseMeasures:

        """

        Measures the case as drawn against the board it must hold.


        Parameters
        ----------
        case : Case
            The case as its design file states it.

        board : Board
            The board as its design file states it.


        Returns
        -------
        CaseMeasures
            The clearance around the board, the thinnest wall, the overhanging area, the mass, and the worst hole-to-post offset.


        Raises
        ------
        TypeError
            If `case` is not a Case, or `board` is not a Board.

        """

        if not isinstance(case, Case):
            raise TypeError(f"case must be a Case. Received: {case} with type {type(case)}")
        if not isinstance(board, Board):
            raise TypeError(f"board must be a Board. Received: {board} with type {type(board)}")


        survey = self.modeler.survey(case, board)
        logger.debug(f"Surveyed a solid of {survey.volume_mm3:.1f} cubic millimeters with {len(survey.pilot_axes)} post axes")

        return CaseMeasures(
            board_clearance_mm=survey.board_clearance_mm,
            thinnest_wall_mm=survey.thinnest_wall_mm,
            overhang_mm2=survey.overhang_mm2,
            mass_g=case.mass_g(survey.volume_mm3),
            post_offset_mm=board.post_offset_mm(survey.pilot_axes),
        )
