"""A18 board images: layer views and annotated before/after crops of the decoupler groups (PNG).

Run from the repository root with KiCad's Python (pcbnew, kicad-cli) and Playwright's Chromium for rasterising:

    /usr/bin/python3 hardware/tzdm-ao-1u/test/a18_views.py BEFORE.kicad_pcb AFTER.kicad_pcb OUT_DIR

Layer views come from `kicad-cli pcb export svg` (KiCad colours, board area only); the rear and B-side views are
mirrored so they read as seen from the rear. Annotations mark each 100 nF decoupler with its routed rail-pad to
supply-pin length from hardware/shared/test/routed_paths.py, so before and after are labelled by the same meter.
Set PLAYWRIGHT_NODE_PATH to the node_modules folder holding playwright (default /opt/node-tools/node_modules).
"""
from pathlib import Path
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile

import pcbnew

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'hardware/shared/test'))
import routed_paths  # noqa: E402

PX_PER_MM = 24
VIEWS = {  # name: (layers, mirrored)
    'top': ('F.Cu,F.Silkscreen,F.Courtyard,Edge.Cuts', False),
    'bottom': ('B.Cu,B.Silkscreen,B.Courtyard,Edge.Cuts', True),
    'in1': ('In1.Cu,Edge.Cuts', False),
    'in2': ('In2.Cu,Edge.Cuts', False),
    'rear-copper': ('B.Cu,In1.Cu,B.Courtyard,Edge.Cuts', True),
}
SHOT_JS = r'''
const { chromium } = require('playwright');
(async () => {
  const jobs = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
  const b = await chromium.launch();
  for (const j of jobs) {
    const p = await b.newPage({ viewport: { width: j.w, height: j.h }, deviceScaleFactor: 1 });
    await p.setContent(j.html);
    await p.screenshot({ path: j.out, clip: j.clip || undefined });
    await p.close();
  }
  await b.close();
})();
'''


def board_box(board):
    bb = board.GetBoardEdgesBoundingBox()
    return [pcbnew.ToMM(v) for v in (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom())]


def export(pcb, layers, mirror, out):
    cmd = ['kicad-cli', 'pcb', 'export', 'svg', '--mode-single', '--page-size-mode', '2', '--exclude-drawing-sheet',
           '-l', layers, '-o', str(out), str(pcb)]
    if mirror:
        cmd.append('--mirror')
    subprocess.run(cmd, check=True, capture_output=True)
    return out.read_text()


def to_px(x, y, box, mirror):
    """Board mm to image px; page-size-mode 2 frames the board edges exactly."""
    x0, y0, x1, _ = box
    u = (x1 - x) if mirror else (x - x0)
    return u * PX_PER_MM, (y - y0) * PX_PER_MM


def page(svg, w, h, marks, title):
    img = base64.b64encode(svg.encode()).decode()
    boxes = ''.join(
        f'<div style="position:absolute;left:{l:.0f}px;top:{t:.0f}px;width:{bw:.0f}px;height:{bh:.0f}px;'
        f'border:2px solid {c};border-radius:3px"></div>'
        f'<div style="position:absolute;left:{l:.0f}px;top:{t + bh + 1:.0f}px;font:bold 13px sans-serif;color:{c};'
        f'background:rgba(255,255,255,.85);padding:0 2px;white-space:nowrap">{txt}</div>'
        for l, t, bw, bh, c, txt in marks)
    head = (f'<div style="position:absolute;left:4px;top:{h + 2}px;font:bold 15px sans-serif;color:#111">{title}</div>'
            if title else '')
    return (f'<html><body style="margin:0;background:#fff"><div style="position:relative;width:{w}px;height:{h + 24}px">'
            f'<img src="data:image/svg+xml;base64,{img}" style="position:absolute;left:0;top:0;width:{w}px;height:{h}px;'
            f'background:#fff">{boxes}{head}</div></body></html>')


def marks_for(board, paths, box, mirror, side):
    """A box round each decoupler and its IC pin, coloured by its routed length (green <= 2.1, amber <= 5)."""
    out = []
    for r in paths['decouplers'] + paths['extra']:
        fp = board.FindFootprintByReference(r['cap'])
        u, pin = r['ic_pin'].split('.')
        pad = board.FindFootprintByReference(u).FindPadByNumber(pin)
        on = 'B' if fp.IsFlipped() else 'F'
        if side and on != side and not (side == 'B' and pad.IsOnLayer(pcbnew.B_Cu)):
            continue
        pts = [fp.GetPosition(), pad.GetPosition()]
        xs = [pcbnew.ToMM(p.x) for p in pts]
        ys = [pcbnew.ToMM(p.y) for p in pts]
        (ax, ay), (bx, by) = to_px(min(xs) - 1.2, min(ys) - 1.0, box, mirror), to_px(max(xs) + 1.2, max(ys) + 1.0, box, mirror)
        v = r['routed_mm']
        c = '#0a8a2a' if v is not None and v <= 2.1 else '#c77700' if v is not None and v <= 5 else '#c0182a'
        out.append((min(ax, bx), min(ay, by), abs(bx - ax), abs(by - ay), c,
                    f"{r['cap']}→{r['ic_pin']} {v} mm{' ' + str(r['vias']) + 'v' if r['vias'] else ''}"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('before')
    ap.add_argument('after')
    ap.add_argument('out')
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    jobs = []
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for tag, pcb in (('before', a.before), ('after', a.after)):
            board = pcbnew.LoadBoard(pcb)
            box = board_box(board)
            w = round((box[2] - box[0]) * PX_PER_MM)
            h = round((box[3] - box[1]) * PX_PER_MM)
            paths = routed_paths.measure(Path(pcb))
            s = paths['summary']
            for name, (layers, mirror) in VIEWS.items():
                if tag == 'before' and name not in ('bottom', 'top', 'rear-copper'):
                    continue
                svg = export(pcb, layers, mirror, d / f'{tag}-{name}.svg')
                side = {'top': 'F', 'bottom': 'B', 'rear-copper': 'B'}.get(name)
                marks = marks_for(board, paths, box, mirror, side) if side else []
                title = (f'{tag}: {name} ({"seen from the rear" if mirror else "seen from the front"}); decoupler mean '
                         f'{s["mean_routed_mm"]} mm, {s["within_2_1_mm"]}/10 within 2.1 mm, {s["within_5_mm"]}/10 within 5 mm')
                jobs.append(dict(html=page(svg, w, h, marks, title), w=w, h=h + 24, out=str(out / f'{tag}-{name}.png')))
    js = Path(tempfile.mkdtemp()) / 'shot.js'
    js.write_text(SHOT_JS)
    (js.parent / 'jobs.json').write_text(json.dumps(jobs))
    env = dict(os.environ, NODE_PATH=os.environ.get('PLAYWRIGHT_NODE_PATH', '/opt/node-tools/node_modules'))
    subprocess.run(['node', str(js), str(js.parent / 'jobs.json')], check=True, env=env)
    print('\n'.join(sorted(re.sub(r'.*/', '', j['out']) for j in jobs)))


if __name__ == '__main__':
    main()
