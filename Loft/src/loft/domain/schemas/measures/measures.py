from pydantic import BaseModel, ConfigDict


class FilterMeasures(BaseModel):

    """

    Domain schema for what was measured on the filter, one field for each number the brief limits.

    """

    cutoff_hz: float
    passband_gain_db: float
    peaking_db: float
    corner_shift_hz: float
    textbook_gap_pct: float

    model_config = ConfigDict(frozen=True)


class CaseMeasures(BaseModel):

    """

    Domain schema for what was measured on the case and its fit to the board.

    """

    board_clearance_mm: float
    thinnest_wall_mm: float
    overhang_mm2: float
    mass_g: float
    post_offset_mm: float

    model_config = ConfigDict(frozen=True)
