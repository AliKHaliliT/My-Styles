import math

from pydantic import BaseModel, ConfigDict, Field

from loft.domain.exceptions import MeasurementError


class Point(BaseModel):

    """

    Domain schema for a place on the floor plan, in millimeters from the board's center.

    """

    x_mm: float
    y_mm: float

    model_config = ConfigDict(frozen=True)


class Board(BaseModel):

    """

    Domain schema for the circuit board as the case meets it, its outline and its mounting holes.

    """

    length_mm: float = Field(gt=0)
    width_mm: float = Field(gt=0)
    thickness_mm: float = Field(gt=0)
    hole_diameter_mm: float = Field(gt=0)
    holes: tuple[Point, ...] = Field(min_length=1)

    model_config = ConfigDict(frozen=True)

    def post_offset_mm(self, axes: tuple[Point, ...]) -> float:

        """

        How far the worst-placed mounting hole sits from the nearest post axis.


        Parameters
        ----------
        axes : tuple[Point, ...]
            The post axes measured on the case.


        Returns
        -------
        offset_mm : float
            The largest distance from any hole's center to the axis nearest to it.


        Raises
        ------
        MeasurementError
            If the case shows no post axis to measure against.

        """

        if not axes:
            raise MeasurementError("The case shows no post axis, so no mounting hole has a post to sit on")

        return max(
            min(math.hypot(hole.x_mm - axis.x_mm, hole.y_mm - axis.y_mm) for axis in axes)
            for hole in self.holes
        )
