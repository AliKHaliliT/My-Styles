from pathlib import Path
from typing import Protocol, runtime_checkable

from loft.domain.schemas.enclosure import Board, Case, SolidSurvey


@runtime_checkable
class ISolidModeler(Protocol):

    """

    Interface defining the solid model of a case, what is measured on it and how it is written out.

    """

    def survey(self, case: Case, board: Board) -> SolidSurvey: ...

    def export(self, case: Case, folder: Path) -> tuple[str, ...]: ...
