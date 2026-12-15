import math
from collections.abc import Iterator

import build123d as bd

from loft.domain.exceptions import ToolFailedError
from loft.domain.schemas.enclosure import Point

# A probe that meets nothing nearer than this has grazed the surface it left, not crossed a wall.
_GRAZE_MM = 1e-6
# Two axes closer than this are one post, met on two faces of the same hole.
_SAME_AXIS_MM = 1e-4
# How far a curved surface may turn across one triangle. A coarse turn keeps the probes few, and every
# probe is still driven from the true surface, so the turn costs coverage and no accuracy.
_FACET_TURN_RADIANS = 0.3

Triangle = tuple[bd.Vector, bd.Vector, bd.Vector]


def _split(triangle: Triangle, spacing_mm: float) -> Iterator[Triangle]:

    """

    Yields the triangle cut in two across its longest edge, again and again, until no edge is longer than the spacing.

    """

    a, b, c = triangle
    edges = ((b - a).length, (c - b).length, (a - c).length)
    longest = max(edges)
    if longest <= spacing_mm:
        yield triangle
        return

    # Turn the triangle until its longest edge runs from a to b, which keeps the way it faces.
    if edges[1] == longest:
        a, b, c = b, c, a
    elif edges[2] == longest:
        a, b, c = c, a, b
    middle = (a + b) * 0.5
    yield from _split((a, middle, c), spacing_mm)
    yield from _split((middle, b, c), spacing_mm)


def provider_to_domain_facets(solid: bd.Part, tolerance_mm: float, spacing_mm: float) -> tuple[tuple[bd.Vector, bd.Vector, float], ...]:

    """

    Convert a provider solid to the facets of its surface, each a center, an outward normal and an area.

    """

    vertices, triangles = solid.tessellate(tolerance_mm, _FACET_TURN_RADIANS)
    facets: list[tuple[bd.Vector, bd.Vector, float]] = []
    for first, second, third in triangles:
        for a, b, c in _split((vertices[first], vertices[second], vertices[third]), spacing_mm):
            cross = (b - a).cross(c - a)
            if cross.length > 0:
                facets.append(((a + b + c) * (1 / 3), cross.normalized(), cross.length / 2))

    return tuple(facets)


def provider_to_domain_thinnest_wall_mm(solid: bd.Part, facets: tuple[tuple[bd.Vector, bd.Vector, float], ...]) -> float:

    """

    Convert a provider solid to the thinnest section met by a probe driven into it under every facet.

    """

    thinnest = math.inf
    for center, normal, _ in facets:
        inward = normal * -1
        depths = sorted((point - center).dot(inward) for point, _ in solid.find_intersection_points(bd.Axis(center, inward)))
        if not depths:
            continue
        # The facet stands a hair off the true surface, so the crossing nearest the facet is the surface the
        # probe enters by, and the next one along is where it leaves the material.
        entry = min(range(len(depths)), key=lambda index: abs(depths[index]))
        if entry + 1 < len(depths) and depths[entry + 1] - depths[entry] > _GRAZE_MM:
            thinnest = min(thinnest, depths[entry + 1] - depths[entry])

    if math.isinf(thinnest):
        raise ToolFailedError("No probe crossed the solid, so it has no wall to measure")

    return thinnest


def provider_to_domain_overhang_mm2(facets: tuple[tuple[bd.Vector, bd.Vector, float], ...], print_up: str, limit_degrees: float) -> float:

    """

    Convert the facets of a provider solid to the area that leans past the limit with nothing printed under it.

    """

    down = bd.Vector(0, 0, -1 if print_up == "+z" else 1)
    plate = max(center.dot(down) for center, _, _ in facets)
    steepest = math.sin(math.radians(limit_degrees))

    return sum(
        area for center, normal, area in facets
        if normal.dot(down) > steepest and center.dot(down) < plate - _GRAZE_MM
    )


def provider_to_domain_pilot_axes(solid: bd.Part, pilot_diameter_mm: float) -> tuple[Point, ...]:

    """

    Convert a provider solid to the axes of its pilot holes, each cylindrical face of the pilot's radius once.

    """

    axes: list[Point] = []
    for face in solid.faces():
        radius, axis = face.radius, face.axis_of_rotation
        if face.geom_type != bd.GeomType.CYLINDER or radius is None or axis is None or abs(radius - pilot_diameter_mm / 2) > _SAME_AXIS_MM:
            continue
        position = axis.position
        if all(math.hypot(position.X - axis.x_mm, position.Y - axis.y_mm) > _SAME_AXIS_MM for axis in axes):
            axes.append(Point(x_mm=position.X, y_mm=position.Y))

    return tuple(axes)
