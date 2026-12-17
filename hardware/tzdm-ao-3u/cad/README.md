# tzdm-ao-3u · cad

A5 owns the design inputs. The panel and the card are versioned together. Phase A has placement only: **HOLD**, not routed.

- `tzdm-ao-3u.kicad_pcb`: the 14.25 × 108 card for the project `tzdm-ao-3u.kicad_pro` (shared `ao.kicad_sch`). Every netlist part is placed, with nets and schematic paths. Generated, do not hand-edit.
- `tzdm-ao-3u-panel.kicad_pcb`: the 3HP 14.90 × 128.50 FR-4 front panel. Generated.
- `tzdm-ao-3u.kicad_dru`: JLCPCB-derived design rules and net-name classes.
- `gen/`: `layout.py` (single geometry source), `gen_board.py`, `gen_panel.py`, `stack.py`, `kutil.py`, `build.sh`.
- `drawings/`: dimensioned SVG exports of card front and rear and panel front, plus the stack edge view.
- [MECHANICAL.md](MECHANICAL.md): width decision, stack-up, placement, panel, tolerance and depth stack, open items.

Regenerate from the repository root with `bash hardware/tzdm-ao-3u/cad/gen/build.sh` (KiCad 10.0.9).
