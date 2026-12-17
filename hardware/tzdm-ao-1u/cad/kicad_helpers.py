"""Small pcbnew helpers shared by gen_board.py and gen_panel.py (KiCad python only)."""
import re
import uuid

import pcbnew

import layout as L

NS = uuid.UUID('6f4b8d0e-2c55-4c41-9a1f-0a0e1a401000')


_COUNT = [0]


def stamp(item):
    """Deterministic KIID per created item, so KiCad's save order is stable between runs."""
    _COUNT[0] += 1
    item.SetUuid(pcbnew.KIID(str(uuid.uuid5(NS, 'item-%d' % _COUNT[0]))))
    return item


def mm(v):
    return pcbnew.FromMM(float(v))


def kpt(x, y):
    return pcbnew.VECTOR2I(mm(L.ORIGIN[0] + x), mm(L.ORIGIN[1] + y))


def segment(board, layer, a, b, width=0.05):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetLayer(layer)
    s.SetWidth(mm(width))
    s.SetStart(kpt(*a))
    s.SetEnd(kpt(*b))
    stamp(s)
    board.Add(s)
    return s


def rect(board, layer, a, b, width=0.05):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_RECT)
    s.SetLayer(layer)
    s.SetWidth(mm(width))
    s.SetStart(kpt(*a))
    s.SetEnd(kpt(*b))
    stamp(s)
    board.Add(s)
    return s


def circle(board, layer, c, d, width=0.1):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_CIRCLE)
    s.SetLayer(layer)
    s.SetWidth(mm(width))
    s.SetCenter(kpt(*c))
    s.SetEnd(kpt(c[0] + d / 2, c[1]))
    stamp(s)
    board.Add(s)
    return s


def outline(board, x0, y0, x1, y1):
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for a, b in zip(corners, corners[1:] + corners[:1]):
        segment(board, pcbnew.Edge_Cuts, a, b, 0.05)


def text(board, s, x, y, layer, size=1.0, thick=0.15, mirror=False, bold=False):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s)
    t.SetLayer(layer)
    t.SetPosition(kpt(x, y))
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(thick))
    t.SetMirrored(mirror)
    t.SetBold(bold)
    stamp(t)
    board.Add(t)
    return t


def dim(board, a, b, height, axis='x', layer=pcbnew.Dwgs_User, size=0.8):
    """Orthogonal dimension along X ('x') or Y ('y'); height offsets the dimension line."""
    d = pcbnew.PCB_DIM_ORTHOGONAL(board)
    d.SetOrientation(pcbnew.PCB_DIM_ORTHOGONAL.DIR_HORIZONTAL if axis == 'x' else pcbnew.PCB_DIM_ORTHOGONAL.DIR_VERTICAL)
    d.SetLayer(layer)
    d.SetStart(kpt(*a))
    d.SetEnd(kpt(*b))
    d.SetHeight(mm(height))
    d.SetUnits(pcbnew.EDA_UNITS_MM)
    d.SetUnitsFormat(pcbnew.DIM_UNITS_FORMAT_NO_SUFFIX)
    d.SetPrecision(pcbnew.DIM_PRECISION_X_XX)
    d.SetLineThickness(mm(0.05))
    d.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    d.SetTextThickness(mm(0.1))
    d.SetArrowLength(mm(0.8))
    d.SetExtensionOffset(mm(0.3))
    d.Update()
    stamp(d)
    board.Add(d)
    return d


def npth(board, ref, x, y, d, value=None):
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID('tzdm-ao-1u-panel', f'NPTH_D{d:.2f}'))
    fp.SetUuid(pcbnew.KIID(str(uuid.uuid5(NS, 'panel-' + ref))))
    fp.SetReference(ref)
    fp.SetValue(value or f'NPTH {d:.2f}')
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    fp.Reference().SetLayer(pcbnew.F_Fab)
    fp.Value().SetLayer(pcbnew.F_Fab)
    fp.SetAttributes(pcbnew.FP_EXCLUDE_FROM_POS_FILES | pcbnew.FP_EXCLUDE_FROM_BOM)
    board.Add(fp)
    pad = pcbnew.PAD(fp)
    pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
    pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
    pad.SetSize(pcbnew.VECTOR2I(mm(d), mm(d)))
    pad.SetDrillSize(pcbnew.VECTOR2I(mm(d), mm(d)))
    pad.SetLayerSet(pad.UnplatedHoleMask())
    fp.Add(pad)
    fp.SetPosition(kpt(x, y))
    return fp


def deterministic_uuids(path, tag):
    t = path.read_text()
    counter = [0]

    def det(m):
        counter[0] += 1
        return f'(uuid "{uuid.uuid5(NS, "%s-%d" % (tag, counter[0]))}")'
    t = re.sub(r'\(uuid "[0-9a-f-]{36}"\)', det, t)
    path.write_text(t)
