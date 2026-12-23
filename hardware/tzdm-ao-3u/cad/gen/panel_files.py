"""Write the picture and the viewer model of the front panel from panel.py: drawings/panel-front.svg and fab/3d/tzdm-ao-3u-panel-viewer.glb.

    /usr/bin/python3 hardware/tzdm-ao-3u/cad/gen/panel_files.py
"""
from pathlib import Path
import sys

import trimesh

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / 'shared/panel')]
import layout as L  # noqa: E402
import panel_art as A  # noqa: E402
from panel import PANEL  # noqa: E402

CAD = HERE.parent


def model(out: Path) -> None:
    """Metal and print in KiCad's GLB frame, with the rear face at 0."""
    scene = trimesh.Scene()
    for mesh in A.meshes(PANEL, 0.0, origin=L.ORIGIN):
        scene.add_geometry(mesh, geom_name='panel')
    out.write_bytes(scene.export(file_type='glb'))


if __name__ == '__main__':
    (CAD / 'drawings/panel-front.svg').write_text(A.svg(PANEL))
    model(Path(sys.argv[1]) if sys.argv[1:] else CAD / 'fab/3d/tzdm-ao-3u-panel-viewer.glb')
