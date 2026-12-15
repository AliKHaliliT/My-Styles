import build123d as bd

from loft.domain.schemas.enclosure import Board, Case

# Every solid is centered on the floor plan and stands on the plane its base names.
_STANDING = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)


def domain_to_provider_shell(case: Case) -> bd.Part:

    """

    Convert a Domain Case to the solid of its floor and walls, without its posts.

    """

    outer = bd.Box(
        case.inner_length_mm + 2 * case.wall_mm,
        case.inner_width_mm + 2 * case.wall_mm,
        case.inner_height_mm + case.floor_mm,
        align=_STANDING,
    )
    cavity = bd.Pos(0, 0, case.floor_mm) * bd.Box(case.inner_length_mm, case.inner_width_mm, case.inner_height_mm, align=_STANDING)

    return bd.Part(outer - cavity)


def domain_to_provider_solid(case: Case) -> bd.Part:

    """

    Convert a Domain Case to the one solid that is printed, the shell with a pierced post at every post position.

    """

    solid = domain_to_provider_shell(case)
    for post in case.posts:
        foot = bd.Pos(post.x_mm, post.y_mm, case.floor_mm)
        column = foot * bd.Cylinder(case.post_diameter_mm / 2, case.post_height_mm, align=_STANDING)
        pilot = foot * bd.Cylinder(case.pilot_diameter_mm / 2, case.post_height_mm, align=_STANDING)
        solid = bd.Part(solid + (column - pilot))

    return solid


def domain_to_provider_board(case: Case, board: Board) -> bd.Part:

    """

    Convert a Domain Board to its solid, resting on the posts of the case.

    """

    resting = bd.Pos(0, 0, case.floor_mm + case.post_height_mm)

    return bd.Part(resting * bd.Box(board.length_mm, board.width_mm, board.thickness_mm, align=_STANDING))
