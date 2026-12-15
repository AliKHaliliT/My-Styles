from pydantic import BaseModel, ConfigDict


class FilterReport(BaseModel):

    """

    Facade schema for what the bench measured on the filter.

    """

    cutoff_hz: float
    passband_gain_db: float
    peaking_db: float
    corner_shift_hz: float
    textbook_gap_pct: float

    model_config = ConfigDict(frozen=True)


class CaseReport(BaseModel):

    """

    Facade schema for what the bench measured on the case and its fit to the board.

    """

    board_clearance_mm: float
    thinnest_wall_mm: float
    overhang_mm2: float
    mass_g: float
    post_offset_mm: float

    model_config = ConfigDict(frozen=True)


class PackageReport(BaseModel):

    """

    Facade schema for the maker's package the bench wrote, the folder and the files in it.

    """

    folder: str
    files: tuple[str, ...]

    model_config = ConfigDict(frozen=True)
