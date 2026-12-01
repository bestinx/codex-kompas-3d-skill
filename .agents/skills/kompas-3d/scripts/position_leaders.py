"""Create native position leaders in a KOMPAS-3D API 7 drawing view."""

from collections.abc import Sequence
from math import isfinite

from inspect_segments import query_interface


POSITION_LEADER = 21  # DrawingObjectTypeEnum.ksDrPosLeader
SHELF_LEFT = -1        # ksShelfDirectionEnum.ksLSLeft
SHELF_RIGHT = 1        # ksShelfDirectionEnum.ksLSRight
POINT_ARROW = 1       # ksArrowEnum.ksPoint

Point = tuple[float, float]


def add_position_leader(
    view,
    api,
    dispatch_iid,
    *,
    position: int,
    shelf: Point,
    branches: Sequence[Sequence[Point]],
    shelf_left: bool = False,
    arrow_type: int = POINT_ARROW,
):
    """Add one position number. Each branch runs from the shelf to its last point.

    Coordinates are in the view. Each branch contains its bends, if any, followed
    by its target point. The caller handles layout, specification and object links.
    """
    import pythoncom
    from win32com.client import VARIANT

    if type(position) is not int or position < 1:
        raise ValueError("position must be a positive integer.")
    if not branches or any(not branch for branch in branches):
        raise ValueError("Provide at least one branch with a target point.")
    for x, y in (shelf, *(point for branch in branches for point in branch)):
        if not isfinite(x) or not isfinite(y):
            raise ValueError("Shelf and branch coordinates must be finite.")

    symbols = query_interface(api.ISymbols2DContainer, view, dispatch_iid)
    leader = symbols.Leaders.Add(POSITION_LEADER)
    try:
        label = query_interface(api.IPositionLeader, leader, dispatch_iid)
        geometry = query_interface(api.IBranchs, leader, dispatch_iid)
        geometry.X0, geometry.Y0 = shelf
        label.ShelfVisible = True
        label.ShelfDirection = SHELF_LEFT if shelf_left else SHELF_RIGHT
        label.Positions.Str = str(position)
        leader.ArrowType = arrow_type
        for branch in branches:
            points = [float(coordinate) for point in branch for coordinate in point]
            index = geometry.BranchCount
            coordinates = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, points)
            if not geometry.AddBranch(index, coordinates):
                raise ValueError(f"KOMPAS-3D rejected branch {index + 1} of position {position}.")
        if not leader.Update() or not leader.Valid or geometry.BranchCount != len(branches):
            raise ValueError(f"KOMPAS-3D did not confirm position {position}.")
    except Exception:
        if leader is not None:
            try:
                leader.Delete()
            except pythoncom.com_error:
                pass  # The caller can discard its working copy after an error.
        raise
    return leader
