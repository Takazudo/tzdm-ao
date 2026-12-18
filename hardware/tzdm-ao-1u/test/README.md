# tzdm-ao-1u · test

A4 owns the design inputs. These are design checks on the generated CAD; there are no measured bench results yet.

- `check_board.py` is the routed-board gate (run with `/usr/bin/python3` from the repo root). It covers everything `check_fit.py` checks and adds:
  - zero unrouted connections
  - no tracks on In1, one continuous filled In1 AGND plane (≥ 80 % of the board), every zone filled
  - Kelvin topology: the OUT_TIP drive (U5.9) and sense (U5.4) legs meet only at the J3 tip pad, using geometric copper contact on every shared layer (T-junctions and mid-segment vias count)
  - silkscreen: no silk text inside any courtyard on its side (no text under a part body), and the J4 pinout on J4's side within 3.0 of its courtyard
  - `cad/fab` BOM/CPL against the netlist, the component inventory's LCSC codes and the board's positions, rotations and sides
  - `placement.json` against the board, and the `cad/assembly3d.py` assembly checks

  It then rejects eight mutated copies: missing part, wrong CPL rotation, removed track, shifted jack, moved panel hole, a via and a track bridging the two Kelvin legs mid-segment, and the J4 pinout moved under the RV2 body. The last result is in `check-board.json`.
- `check_fit.py` is the placement gate. It checks netlist completeness, footprints, values, UUID paths and pad nets; the rail and face envelope; rear SMT clearance from front THT pads; panel holes against part axes; and KiCad DRC with parity. It rejects four mutated copies. The last result is in `check-fit.json`.
- `board-review.md`: return paths, grounding, decoupling and sense loops, with measured numbers.
- `manufacturability.md`: JLCPCB fabrication and assembly review.
- `routing-attempts.md`: why 14HP.
- `width-study.md` / `.json` / `-table.md`: the mechanical width study.
- `mechanical.md`: the depth and tolerance stack. Its computed values are in `stack.json`, and the 3D assembly results (collisions, axes, LEDs, J4 access, projections, depth, holds, negative cases) are in `assembly3d.json`, from `/usr/bin/python3 cad/assembly3d.py` (`--check` to verify).
