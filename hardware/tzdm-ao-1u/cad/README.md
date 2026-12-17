# tzdm-ao-1u · cad

A4 owns the design inputs. Version the panel and board together. This is the placement phase: the board is placed and has net assignments, but **no routing or zones yet** (HOLD).

- `layout.py` is the single geometry source: 12HP Intellijel 1U face, stations, lights, J4, allowances and the depth constants.
- `gen_board.py` (KiCad python) writes `tzdm-ao-1u.kicad_pcb`, `placement.json` and `tzdm-ao-1u.kicad_dru` (JLC-derived rules plus power/signal/sense class rules), from the native netlist of `tzdm-ao-1u.kicad_sch`, which instantiates `../../shared/ao.kicad_sch`. `tzdm-ao-1u.kicad_pro` stays as `hardware/shared/gen/generate.py` writes it.
- `gen_panel.py` (KiCad python) writes `tzdm-ao-1u-panel.kicad_pcb` and `tzdm-ao-1u-panel.kicad_pro`: a 1.6 FR-4 panel with silk artwork and NPTH holes.
- `width_study.py` runs the 10/12/14HP decision. `stack_drawing.py` computes the depth stack and draws it.
- `build.sh` regenerates every committed output, including `drawings/*.svg`. All generators are deterministic: two runs give identical bytes.

Reports and checks are in `../test/`: `width-study.md`, `mechanical.md` and `check_fit.py`.
