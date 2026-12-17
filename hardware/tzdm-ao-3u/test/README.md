# tzdm-ao-3u · test

A5 owns the design inputs. This folder stores revision-specific ERC, DRC, fit and electrical reports. No measured results yet.

- `width_study.py` writes `width-study.md` and `width-study.json`: 2HP, 3HP and 4HP margins against the shared footprints. `--check` detects drift.
- `check_fit.py` (run with `/usr/bin/python3`) writes `fit-report.json`. It covers netlist completeness, panel-axis coincidence, courtyards, KiCad DRC with schematic parity, the rail and HP envelopes and lamp-guide clearance. It also runs four mutation tests, each of which must be rejected. Unrouted connections are reported as expected in phase A.
- `depth-stack.json` comes from `../cad/gen/stack.py`.
