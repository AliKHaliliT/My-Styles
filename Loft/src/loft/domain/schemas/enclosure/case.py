from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from loft.domain.schemas.enclosure.board import Point


class Case(BaseModel):

    """

    Domain schema for the printed case, an open tray with a post under each mounting hole of the board.

    """

    inner_length_mm: float = Field(gt=0)
    inner_width_mm: float = Field(gt=0)
    inner_height_mm: float = Field(gt=0)
    wall_mm: float = Field(gt=0)
    floor_mm: float = Field(gt=0)
    post_diameter_mm: float = Field(gt=0)
    post_height_mm: float = Field(gt=0)
    pilot_diameter_mm: float = Field(gt=0)
    posts: tuple[Point, ...] = Field(min_length=1)
    density_g_per_cm3: float = Field(gt=0)
    print_up: Literal["+z", "-z"]
    overhang_limit_degrees: float = Field(gt=0, lt=90)

    model_config = ConfigDict(frozen=True)

    def mass_g(self, volume_mm3: float) -> float:

        """

        The mass of the case printed solid, from its volume and the density of its material.

        """

        return volume_mm3 / 1000 * self.density_g_per_cm3


class SolidSurvey(BaseModel):

    """

    Domain schema for what a modeler measured on the solid it built from a case and its board.

    """

    volume_mm3: float = Field(ge=0)
    thinnest_wall_mm: float = Field(ge=0)
    overhang_mm2: float = Field(ge=0)
    board_clearance_mm: float = Field(ge=0)
    pilot_axes: tuple[Point, ...]

    model_config = ConfigDict(frozen=True)
