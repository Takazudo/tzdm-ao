# tzdm-ao-3u · test

A5 owns the design inputs. This folder stores revision-specific fit and board reports. There are no measured hardware results yet.

- `width_study.py` writes `width-study.md` and `width-study.json`: 2HP, 3HP and 4HP margins against the shared footprints, and the routing outcome per HP. `--check` detects drift.
- `check_fit.py` (run with `/usr/bin/python3`) writes `fit-report.json` with `--write`. It covers netlist completeness, panel-axis coincidence, courtyards, KiCad DRC with schematic parity, the rail and HP envelopes at the regular ±0.20 outline, and lamp-guide clearance. It runs four mutation tests, each of which must be rejected.
- `check_board.py` (run with `/usr/bin/python3`) writes `board-report.json` with `--write`. It requires DRC with schematic parity at 0 violations, 0 unconnected, 0 parity issues and no exclusions. It checks the layer rules (In2 AGND only, one piece, ≥80 % of the card) and reconciles the BOM and CPL against the schematic fields, the board and `inventory.json` (positions, rotations, sides). It reuses the fit checks and an analytic panel-side height stack (part heights with fact IDs, 0.5 minimum gap). It also records per-net statistics. Six mutations must be rejected: missing part, wrong CPL rotation, removed track, shifted jack, moved panel hole, oversize pot body. DRC runs on copies, because kicad-cli rewrites the `.kicad_pro` beside the board.
- `depth-stack.json` comes from `../cad/gen/stack.py`.
