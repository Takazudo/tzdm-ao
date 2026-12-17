"""Small pcbnew helpers shared by the board and panel generators (KiCad 10)."""
import re
import uuid

import pcbnew

import layout as L

NS = uuid.UUID('6f1d3b52-3a0e-4d0e-9a51-7a6f2c3e0a35')


def mm(v):
    return pcbnew.FromMM(float(v))


def pt(x, y):
    a, b = L.k(x, y)
    return pcbnew.VECTOR2I(mm(a), mm(b))


def frame(v):
    return pcbnew.ToMM(v.x) - L.ORIGIN[0], pcbnew.ToMM(v.y) - L.ORIGIN[1]


def segment(board, a, b, layer, width):
    s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(pt(*a))
    s.SetEnd(pt(*b))
    s.SetLayer(layer)
    s.SetWidth(mm(width))
    board.Add(s)
    return s


def rect(board, x0, y0, x1, y1, layer, width):
    for a, b in [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]:
        segment(board, a, b, layer, width)


def circle(board, c, d, layer, width):
    s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_CIRCLE)
    s.SetCenter(pt(*c))
    s.SetEnd(pt(c[0] + d / 2, c[1]))
    s.SetLayer(layer)
    s.SetWidth(mm(width))
    board.Add(s)
    return s


def text(board, value, at, layer, size=1.0, thick=0.15, angle=0, mirrored=False, justify=None):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(value)
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(thick))
    t.SetTextAngleDegrees(angle)
    t.SetMirrored(mirrored)
    if justify == 'left':
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
    elif justify == 'right':
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_RIGHT)
    t.SetPosition(pt(*at))
    board.Add(t)
    return t


def dim(board, a, b, height, layer=pcbnew.Dwgs_User, size=0.8, orthogonal=None):
    if orthogonal is None:
        d = pcbnew.PCB_DIM_ALIGNED(board)
    else:
        d = pcbnew.PCB_DIM_ORTHOGONAL(board)
        d.SetOrientation(pcbnew.PCB_DIM_ORTHOGONAL.DIR_HORIZONTAL if orthogonal == 'h'
                         else pcbnew.PCB_DIM_ORTHOGONAL.DIR_VERTICAL)
    d.SetStart(pt(*a))
    d.SetEnd(pt(*b))
    d.SetHeight(mm(height))
    d.SetLayer(layer)
    d.SetPrecision(pcbnew.DIM_PRECISION_X_XX)
    d.SetUnitsMode(pcbnew.DIM_UNITS_MODE_MM)
    d.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    d.SetLineThickness(mm(0.05))
    d.SetTextThickness(mm(0.1))
    d.SetArrowLength(mm(0.6))
    d.SetExtensionOffset(mm(0.3))
    board.Add(d)
    return d


def npth_footprint(board, ref, value, at, drill, slot=None, keepout=None):
    """Board-only NPTH footprint. slot=(length, width) gives a horizontal oblong hole."""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPIDAsString(ref)  # generated in place, no library
    fp.SetReference(ref)
    fp.SetValue(value)
    fp.Reference().SetLayer(pcbnew.F_Fab)
    fp.Value().SetLayer(pcbnew.F_Fab)
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    fp.SetAttributes(pcbnew.FP_BOARD_ONLY | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
    pad = pcbnew.PAD(fp)
    pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
    pad.SetNumber('')
    if slot:
        length, width = slot
        pad.SetShape(pcbnew.PAD_SHAPE_OVAL)
        pad.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG)
        pad.SetSize(pcbnew.VECTOR2I(mm(length), mm(width)))
        pad.SetDrillSize(pcbnew.VECTOR2I(mm(length), mm(width)))
    else:
        pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
        pad.SetSize(pcbnew.VECTOR2I(mm(drill), mm(drill)))
        pad.SetDrillSize(pcbnew.VECTOR2I(mm(drill), mm(drill)))
    pad.SetLayerSet(pcbnew.PAD.UnplatedHoleMask())
    fp.Add(pad)
    if keepout:
        for layer in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
            c = pcbnew.PCB_SHAPE(fp, pcbnew.SHAPE_T_CIRCLE)
            c.SetCenter(pcbnew.VECTOR2I(0, 0))
            c.SetEnd(pcbnew.VECTOR2I(mm(keepout / 2), 0))
            c.SetLayer(layer)
            c.SetWidth(mm(0.05))
            fp.Add(c)
    fp.SetPosition(pt(*at))
    board.Add(fp)
    return fp


def top_level(text_):
    """Split '(kicad_pcb ...)' into its depth-1 child spans (strings respected)."""
    items, depth, start, i, n = [], 0, None, 0, len(text_)
    while i < n:
        ch = text_[i]
        if ch == '"':
            i += 1
            while text_[i] != '"':
                i += 2 if text_[i] == '\\' else 1
        elif ch == '(':
            depth += 1
            if depth == 2:
                start = i
        elif ch == ')':
            if depth == 2:
                items.append(text_[start:i + 1])
            depth -= 1
        i += 1
    return items


ORDERED = ('footprint', 'gr_', 'dimension', 'zone', 'segment', 'via', 'group')


def normalize(path, stackup=None):
    """Sort drawable items by content, renumber UUIDs in file order, add stackup.

    pcbnew writes items in KIID order and KIIDs are random, so sorting first makes the
    output byte-reproducible.
    """
    text_ = path.read_text()
    items = top_level(text_)
    head = [t for t in items if not t[1:].startswith(ORDERED)]
    body = [t for t in items if t[1:].startswith(ORDERED)]
    strip = re.compile(r'\(uuid "[0-9a-f-]{36}"\)')
    body.sort(key=lambda t: (ORDERED.index(next(k for k in ORDERED if t[1:].startswith(k))), strip.sub('', t)))
    text_ = '(kicad_pcb\n\t' + '\n\t'.join(head + body) + '\n)\n'
    count = [0]

    def sub(_m):
        count[0] += 1
        return f'(uuid "{uuid.uuid5(NS, path.stem + str(count[0]))}")'
    text_ = strip.sub(sub, text_)
    if stackup and '(stackup' not in text_:
        text_ = text_.replace('\t(setup\n', '\t(setup\n' + stackup, 1)
    path.write_text(text_)
