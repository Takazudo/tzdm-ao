"""Per-placement assembly facts read from a native KiCad board file.

The board is the authority for side, mount type and solder joints: a footprint's `(attr ...)` gives
SMT or THT, its `(layer ...)` gives the side it is placed on, and each plated `thru_hole` pad is one
hand or selective solder joint. Footprints marked exclude_from_bom, board_only or dnp are not assembled.

    from board_facts import board_parts, summarize
    parts = board_parts(Path('hardware/tzdm-ao-1u/cad/tzdm-ao-1u.kicad_pcb').read_text())
"""
from __future__ import annotations

import re

BOARDS = {
    'tzdm-ao-1u': 'hardware/tzdm-ao-1u/cad/tzdm-ao-1u.kicad_pcb',
    'tzdm-ao-3u': 'hardware/tzdm-ao-3u/cad/tzdm-ao-3u.kicad_pcb',
}
SIDES = {'F.Cu': 'top', 'B.Cu': 'bottom'}


class BoardError(ValueError):
    pass


def footprint_blocks(text: str):
    """Yield the text of each top-level (footprint ...) block, balanced on parentheses outside strings."""
    for m in re.finditer(r'\n\t\(footprint "', text):
        depth, i, in_str = 0, m.start() + 2, False
        while i < len(text):
            c = text[i]
            if in_str:
                if c == '\\':
                    i += 1
                elif c == '"':
                    in_str = False
            elif c == '"':
                in_str = True
            elif c == '(':
                depth += 1
            elif c == ')':
                depth -= 1
                if depth == 0:
                    yield text[m.start() + 2:i + 1]
                    break
            i += 1
        else:
            raise BoardError('unbalanced footprint block')


def mount_of(attr: str) -> str:
    words = attr.split()
    if 'through_hole' in words:
        return 'THT'
    if 'smd' in words:
        return 'SMT'
    return 'none'


def board_parts(text: str) -> dict[str, dict]:
    """Assembled placements only: {ref: {footprint, side, mount, tht_joints}}."""
    parts = {}
    for block in footprint_blocks(text):
        name = re.match(r'\(footprint "([^"]+)"', block).group(1)
        ref = re.search(r'\(property "Reference" "([^"]+)"', block)
        layer = re.search(r'\n\t\t\(layer "([^"]+)"\)', block)
        attr = re.search(r'\n\t\t\(attr ([^)]*)\)', block)
        if not (ref and layer):
            raise BoardError(f'{name}: missing reference or layer')
        words = attr.group(1).split() if attr else []
        if {'exclude_from_bom', 'board_only', 'dnp'} & set(words):
            continue
        ref = ref.group(1)
        if ref in parts:
            raise BoardError(f'duplicate reference {ref}')
        if layer.group(1) not in SIDES:
            raise BoardError(f'{ref}: unexpected layer {layer.group(1)}')
        mount = mount_of(attr.group(1)) if attr else 'none'
        if mount == 'none':
            raise BoardError(f'{ref}: footprint {name} declares neither smd nor through_hole')
        joints = len(re.findall(r'\(pad "[^"]*" thru_hole', block))
        if mount == 'SMT' and joints:
            raise BoardError(f'{ref}: SMT footprint {name} has {joints} plated through-hole pads')
        if mount == 'THT' and not joints:
            raise BoardError(f'{ref}: THT footprint {name} has no plated through-hole pad')
        parts[ref] = {'footprint': name.split(':')[-1], 'side': SIDES[layer.group(1)], 'mount': mount, 'tht_joints': joints}
    return parts


def summarize(parts: dict[str, dict]) -> dict[str, int]:
    out = {'placements': len(parts), 'smt': 0, 'tht': 0, 'tht_joints': 0,
           'smt_top': 0, 'smt_bottom': 0, 'tht_top': 0, 'tht_bottom': 0}
    for p in parts.values():
        k = p['mount'].lower()
        out[k] += 1
        out[f"{k}_{p['side']}"] += 1
        out['tht_joints'] += p['tht_joints']
    return out
