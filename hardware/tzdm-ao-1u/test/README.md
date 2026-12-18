# tzdm-ao-1u · test

A4 owns the design inputs. These are design checks on the generated CAD; there are no measured bench results yet.

- `check_board.py` is the routed-board gate (run with `/usr/bin/python3` from the repo root). It covers everything `check_fit.py` checks and adds:
  - zero unrouted connections
  - no tracks on the plane layer (`layout.PLANE_LAYER`: In2 for the adopted `a10` routing, In1 for `a4`), one continuous filled AGND plane there (≥ 80 % of the board), every zone filled
  - Kelvin topology: the OUT_TIP drive (U5.9) and sense (U5.4) legs meet only at the J3 tip pad, using geometric copper contact on every shared layer (T-junctions and mid-segment vias count)
  - silkscreen: no silk text inside any courtyard on its side (no text under a part body), and the J4 pinout on J4's side within 3.0 of its courtyard
  - `cad/fab` BOM/CPL against the netlist, the component inventory's LCSC codes and the board's positions, rotations and sides
  - `placement.json` against the board, and the `cad/assembly3d.py` assembly checks

  It then rejects nine mutated copies: missing part, wrong CPL rotation, removed track, shifted jack, moved panel hole, a via and a track bridging the two Kelvin legs mid-segment, the J4 pinout moved under the RV2 body, and a signal track on the plane layer. The last result is in `check-board.json`.
- `check_fit.py` is the placement gate. It checks netlist completeness, footprints, values, UUID paths and pad nets; the rail and face envelope; rear SMT clearance from front THT pads; panel holes against part axes; and KiCad DRC with parity. It rejects four mutated copies. The last result is in `check-fit.json`.
- `board-review.md`: return paths, grounding, decoupling and sense loops, with measured numbers.
- `manufacturability.md`: JLCPCB fabrication and assembly review.
- `routing-attempts.md`: why 14HP, and the A10 re-route (plane on In2).
- `measure_routing.py`: copper metrics of any board file as JSON, and `--compare` tables; `routing-compare.json` / `.md` hold the A4 vs A10 comparison and the read-only 3U measurement.
- `width-study.md` / `.json` / `-table.md`: the mechanical width study.
- `mechanical.md`: the depth and tolerance stack. Its computed values are in `stack.json`, and the 3D assembly results (collisions, axes, LEDs, J4 access, projections, depth, holds, negative cases) are in `assembly3d.json`, from `/usr/bin/python3 cad/assembly3d.py` (`--check` to verify).
