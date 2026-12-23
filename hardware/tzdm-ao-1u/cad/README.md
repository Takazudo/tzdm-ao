# tzdm-ao-1u · cad

A4 owns the design inputs. Version the panel and board together. The board is **routed at 14HP**: four layers, 0.8 mm, In2 a continuous AGND plane next to the rear ICs (routing `a10`, issue #24, re-cut for the Eurorack 10-pin J4; the `a4` and `a10-plane` sessions belong to the JST J4 placement and replay only at fb64025). KiCad DRC with schematic parity gives 0 violations, 0 unconnected, 0 parity. Nothing is ordered or bench-proven (HOLD).

- `layout.py` is the single geometry source: Intellijel 1U face (`AO1U_HP`, default 14), stations, lights, J4, allowances and depth constants. 12HP geometry is kept for the width study.
- `gen_board.py` (KiCad python) writes `tzdm-ao-1u.kicad_pcb`, `placement.json` and `tzdm-ao-1u.kicad_dru` from the native netlist of `tzdm-ao-1u.kicad_sch`, which instantiates `../../shared/ao.kicad_sch`. The placer runs in this order:
  1. ICs at anchors.
  2. A rear silk window for the J4 pinout beside J4, within 3 mm of its courtyard, then the power-entry chain.
  3. Summing networks, compensation capacitors and Kelvin parts at their IC pins (`a10`: before the power-entry chain).
  4. Decouplers at their IC supply pins, then test pads, then everything else.
  5. A wirelength refinement, during which the parts from steps 1–3 stay locked (`a10`: then two sweeps with an 8 mm window and two more at 3 mm).
  `tzdm-ao-1u.kicad_pro` stays byte for byte as `hardware/shared/gen/generate.py` writes it.
- `route_board.py` (KiCad python) runs these steps:
  1. Fan the AGND SMD pads out to the plane.
  2. Pre-route the Kelvin output: separate drive (U5.9, 0.30) and sense (U5.4, 0.20) legs on the inner routing layer (In1 for `a10`), meeting only at the J3 tip pad. The second leg's fanout and lane keep clear of every item of the first leg (pad, stub, via, tracks), not only of other nets.
  3. Export Specctra with the plane layer as `power`, then import the committed session (`route/tzdm-ao-1u-a10.ses`; `a4` uses `route/tzdm-ao-1u.ses`).
  4. Move any router via that breaks the 0.45 hole-to-hole rule, drop router segments within the class clearance of other-net copper, remove dangling ends and close any leftovers with `maze.py` (`a10`: the negotiated rip-up, then a second stub sweep).
  5. Pour AGND on the three routing layers, place the silk (`silk.py`) and fill the zones. Silk text never sits inside a courtyard on its side; refdes that do not fit stay hidden.
  `--reroute` re-runs freerouting through `route/FrDriver.java` (single thread; `--keep DIR` keeps the DSN, log and sessions). See `../test/routing-attempts.md`.
- `gen_panel.py` (KiCad python) writes `tzdm-ao-1u-panel.kicad_pcb`/`.kicad_pro`: a 2.0 black anodised aluminium panel with white print, nine round holes and two screw slots. `panel.py` holds the names and the signal path, `../../shared/panel/` draws the rest (a checked copy from tzdm-central, [style guide](https://tzdm.zudolab.dev/docs/architecture/panels/)). `panel_files.py` writes the panel drawings.
- `layout.py` reads footprint courtyards by parsing each graphic s-expression on its own.
- `tzdm-ao-1u.kicad_dru` also holds two rules for the secondary AGND pours on the routing layers: THT pads do not connect to them, and SMD pads need one resolved spoke. Every AGND pad already reaches the plane.
- `width_study.py` runs the 10/12/14HP decision. `stack_drawing.py` computes and draws the depth stack.
- `assembly3d.py` (KiCad python + trimesh) builds `fab/3d/tzdm-ao-1u-assembly.glb` from the given board and panel with drawing-derived pot, jack, J4 and LED geometry and labelled envelopes (`hardware/shared/gen/model_geometry.py`). It checks collisions, panel axes, light columns, J4 access, shaft and bushing projection and depth, and `--check` proves the outputs reproduce.
- `fab.py` writes `fab/`:
  - `gerber/` and `panel-gerber/`: Gerbers plus PTH/NPTH drill and maps.
  - `tzdm-ao-1u-bom.csv` and `tzdm-ao-1u-cpl.csv`: JLC format, LCSC codes taken only from the schematic.
  - `assembly/`: assembly drawings (SVG/PDF) and per-layer copper PDFs.
  - `renders/`: PNG renders.
  - `3d/`: board, panel and assembly GLBs.
  - `manifest.json`: the hashes.
  STEP files are written only with `--step DIR` and are not committed.
- `build.sh` regenerates every committed output. Two runs give identical bytes.

Reports and checks are in `../test/`: `check_board.py`, `check_fit.py`, `measure_routing.py`, `routing-compare.md`, `board-review.md`, `manufacturability.md`, `routing-attempts.md`, `mechanical.md` and `width-study.md`.
