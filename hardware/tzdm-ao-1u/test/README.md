# tzdm-ao-1u · test

A4 owns the design inputs. Store revision-specific ERC, DRC, fit and electrical reports here. There are no measured results yet.

- `check_fit.py` (run with `/usr/bin/python3` from the repo root) checks:
  - netlist placement completeness, footprints, values, UUID paths and pad nets
  - rail and face envelopes, and courtyard edge allowance
  - rear SMT clearance from front THT pads
  - panel outline and hole-to-axis coincidence
  - KiCad DRC with schematic parity on the board, and DRC on the panel

  It then rejects four mutated copies: missing part, wrong footprint, shifted jack and overlapping courtyard. Unrouted connections are counted and reported, never hidden. The last result is in `check-fit.json`.
- `width-study.md` / `.json` / `-table.md` hold the width decision. `mechanical.md` holds the tolerance and depth stack. `stack.json` holds the computed stack.
