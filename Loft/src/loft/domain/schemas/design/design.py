from pydantic import BaseModel, ConfigDict

from loft.domain.schemas.circuit import LowPassFilter
from loft.domain.schemas.enclosure import Board, Case


class Design(BaseModel):

    """

    Domain schema for the whole design as its text files state it, the circuit, its board and its case.

    """

    circuit: LowPassFilter
    board: Board
    case: Case

    model_config = ConfigDict(frozen=True)
