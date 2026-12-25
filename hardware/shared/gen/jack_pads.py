"""Jack pads in the routing sessions and on the finished boards.

The committed freerouting sessions were made with the pads of the first jack (Qingpu WQP518MA). Since rev A25 the
boards carry the HOAUC PJ-301CM, whose pins are 0.1 to 0.4 mm off. The placed board gets the pads of the session, so the
session still fits and the placement search finds the same places; after the import the pads go to their real places and the tracks in the way are drawn again.
"""
import pcbnew

FP = 'Jack_3.5mm_HOAUC_PJ301CM'
# pad: distance from the barrel axis (tip side positive), size, drill. SESSION: the pads of the first jack.
REAL = {'S': (-6.25, (1.9, 1.7), 1.2), 'TN': (-3.5, (2.0, 2.0), 1.4), 'T': (4.5, (2.0, 2.0), 1.4)}
SESSION = {'S': (-6.48, (1.93, 1.83), 1.22), 'TN': (-3.38, (2.13, 2.13), 1.42), 'T': (4.92, (2.13, 2.13), 1.43)}

# Courtyard and body, y of the sleeve side and of the tip side.
REAL_Y = {'F.Courtyard': (-7.35, 5.95), 'F.Fab': (-4.8, 5.7)}
SESSION_Y = {'F.Courtyard': (-7.65, 6.25), 'F.Fab': (-4.5, 6.0)}


def change(fp, to_session):
    """Give one jack footprint the geometry of the session, or the real one. It must have the other one."""
    mm = pcbnew.FromMM
    old, new = (REAL, SESSION) if to_session else (SESSION, REAL)
    old_y, new_y = (REAL_Y, SESSION_Y) if to_session else (SESSION_Y, REAL_Y)
    turn = fp.GetOrientation()
    fp.SetOrientation(pcbnew.ANGLE_0)
    for p in fp.Pads():
        y, size, drill = old[p.GetNumber()]
        at = p.GetFPRelativePosition()
        assert (at.x, at.y, *p.GetSize(), p.GetDrillSize().x) == (0, mm(y), mm(size[0]), mm(size[1]), mm(drill)), p.GetNumber()
        y, size, drill = new[p.GetNumber()]
        p.SetFPRelativePosition(pcbnew.VECTOR2I(0, mm(y)))
        p.SetSize(pcbnew.VECTOR2I(mm(size[0]), mm(size[1])))
        p.SetDrillSize(pcbnew.VECTOR2I(mm(drill), mm(drill)))
    for g in fp.GraphicalItems():
        layer = g.GetLayerName()
        if not isinstance(g, pcbnew.PCB_SHAPE) or g.GetShape() == pcbnew.SHAPE_T_CIRCLE or layer not in old_y:
            continue
        for get, put in ((g.GetStart, g.SetStart), (g.GetEnd, g.SetEnd)):
            at = get()
            side = [mm(o) + fp.GetPosition().y for o in old_y[layer]].index(at.y)
            put(pcbnew.VECTOR2I(at.x, mm(new_y[layer][side]) + fp.GetPosition().y))
    fp.SetOrientation(turn)


def correct(board):
    """Move the jack pads of the board from the session to the real place; returns the moved pads."""
    pads = []
    for fp in board.GetFootprints():
        if str(fp.GetFPID().GetUniStringLibItemName()) == FP:
            change(fp, to_session=False)
            pads += list(fp.Pads())
    assert len(pads) == 9, len(pads)
    return pads
