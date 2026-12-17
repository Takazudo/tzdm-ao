#!/usr/bin/env python3
"""Regenerate the shared AO sheet and both variant root projects. --check rejects drift."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from core import LibrarySymbol, parse, tokens, children, render_shared  # noqa: E402
import spec  # noqa: E402

REPO = HERE.parents[2]
LIBFILE = HERE.parent / 'lib' / 'tzdm-ao.kicad_sym'
VARIANTS = ('tzdm-ao-1u', 'tzdm-ao-3u')
SHEET = 'hardware/shared/ao.kicad_sch'


def load_library() -> dict[str, LibrarySymbol]:
    text = LIBFILE.read_text()
    root, _ = parse(tokens(text))
    out = {}
    for node in children(root, 'symbol'):
        name = node[1]
        # Re-serialize from the source text for the exact body.
        start = text.index(f'(symbol "{name}"')
        depth = 0
        for j in range(start, len(text)):
            depth += text[j] == '('
            depth -= text[j] == ')'
            if depth == 0:
                break
        body = text[start:j + 1]
        lib_id = f'{spec.LIB}:{name}'
        tmp = HERE / '.symbol.tmp'
        sym = LibrarySymbol.from_fixture(lib_id, _write(tmp, body))
        out[lib_id] = sym
    (HERE / '.symbol.tmp').unlink(missing_ok=True)
    return out


def _write(p: Path, body: str) -> Path:
    p.write_text(body)
    return p


def project_files(variant: str) -> dict[str, str]:
    pro = {'meta': {'filename': f'{variant}.kicad_pro', 'version': 3}, 'sheets': [], 'text_variables': {},
           'erc': {'erc_exclusions': []}}
    return {
        f'hardware/{variant}/cad/{variant}.kicad_pro': json.dumps(pro, indent=2) + '\n',
        f'hardware/{variant}/cad/sym-lib-table': '(sym_lib_table\n  (version 7)\n  (lib (name "tzdm-ao") (type "KiCad") (uri "${KIPRJMOD}/../../shared/lib/tzdm-ao.kicad_sym") (options "") (descr "AO shared library"))\n)\n',
        f'hardware/{variant}/cad/fp-lib-table': '(fp_lib_table\n  (version 7)\n  (lib (name "tzdm-ao") (type "KiCad") (uri "${KIPRJMOD}/../../shared/lib/tzdm-ao.pretty") (options "") (descr "AO shared footprints"))\n)\n',
    }


def files() -> dict[str, str]:
    library = load_library()
    family = spec.build()
    rendered = render_shared(family, library, {v: '../../shared/ao.kicad_sch' for v in VARIANTS}, spec.INSTANCE)
    out = {SHEET: rendered['child']}
    for v in VARIANTS:
        out[f'hardware/{v}/cad/{v}.kicad_sch'] = rendered[f'root:{v}']
        out.update(project_files(v))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    generated = files()
    if a.check:
        drift = [k for k, v in generated.items() if not (REPO / k).exists() or (REPO / k).read_text() != v]
        for k in drift:
            print('DRIFT', k)
        return 1 if drift else 0
    for k, v in generated.items():
        (REPO / k).parent.mkdir(parents=True, exist_ok=True)
        (REPO / k).write_text(v)
    print(f'{len(generated)} files written')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
