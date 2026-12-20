"""Schematic parts declared as awaiting board placement (hardware/shared/pending-layout.json).

Parity checks call `pending(read)` and drop these references from schematic-vs-board and inventory-vs-BOM
comparisons. `guard(...)` fails when a pending reference already exists on its board or is unknown to the
schematic or inventory, so the list cannot hide a real mismatch or outlive the layout that places the part.
"""
import json

PENDING = 'hardware/shared/pending-layout.json'


def pending(read):
    """Return {board: set(refs)}; `read(path)` returns text or raises FileNotFoundError when absent."""
    try:
        data = json.loads(read(PENDING))
    except FileNotFoundError:
        return {}
    out = {}
    for board, refs in data.get('boards', {}).items():
        if len(set(refs)) != len(refs):
            raise SystemExit(f'{PENDING}: duplicate reference for {board}')
        out[board] = set(refs)
    return out


def guard(board, refs, on_board, known):
    """Problems for pending `refs` on `board`: present on the board, or not declared by schematic/inventory."""
    problems = []
    placed = sorted(refs & set(on_board))
    if placed:
        problems.append(f'{board}: pending-layout references are already on the board, remove them from {PENDING}: {placed}')
    unknown = sorted(refs - set(known))
    if unknown:
        problems.append(f'{board}: pending-layout references not in the schematic or inventory: {unknown}')
    return problems
